import os
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Query, BackgroundTasks, Form, Request
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.core.config import settings
from app.core.dependencies import get_current_user, check_permission
from app.db.models import User, Category
from app.services.document_service import (
    save_upload_file, create_document_record, list_documents,
    get_document_by_id, delete_document, update_document_status,
    create_category, update_category, delete_category, list_categories, build_category_tree
)
from app.services.preview_service import build_preview
from app.services.rag_service import rag_service
from app.services.wiki_service import generate_wiki_task
from app.services.audit_service import log_audit
from app.schemas.document import DocumentOut, CategoryCreate, CategoryBase, DocumentCategoryUpdate, PreviewOut

router = APIRouter(prefix="/documents", tags=["文档管理"])


@router.get("")
def get_documents(
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    status: Optional[str] = None,
    keyword: Optional[str] = None,
    category_id: Optional[int] = None,
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("document:view"))
):
    result = list_documents(db, skip=skip, limit=limit, status=status, keyword=keyword, category_id=category_id)
    return {"code": 200, "data": {"total": result.total, "items": result.items}}


@router.post("/upload")
async def upload_document(
    request: Request,
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    category_id: Optional[int] = Form(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("document:create"))
):
    try:
        filename, file_path, file_size, file_type = save_upload_file(file)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    from app.schemas.document import DocumentCreate
    doc_in = DocumentCreate(
        filename=filename,
        original_name=file.filename,
        file_path=file_path,
        file_type=file_type,
        file_size=file_size,
        uploaded_by=current_user.id,
        category_id=category_id,
    )
    doc = create_document_record(db, doc_in)

    # Get category name for indexing
    category_name = doc.category.name if doc.category else None

    # Process in background: indexing + wiki generation
    background_tasks.add_task(
        process_document_task, db, doc.id, file_path, file_type, file.filename, category_name
    )
    background_tasks.add_task(
        generate_wiki_task, doc.id
    )

    log_audit(
        db, current_user, "create", "document",
        resource_id=doc.id,
        resource_name=doc.original_name,
        detail={"category_id": category_id, "file_type": file_type, "file_size": file_size},
        request=request,
    )

    return {"code": 200, "message": "上传成功，正在处理中", "data": DocumentOut.model_validate(doc).model_dump()}


@router.put("/{doc_id}/category")
def update_document_category(
    request: Request,
    doc_id: int,
    body: DocumentCategoryUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("document:update"))
):
    doc = get_document_by_id(db, doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="文档不存在")

    old_category_id = doc.category_id
    doc.category_id = body.category_id
    db.commit()
    db.refresh(doc)

    log_audit(
        db, current_user, "update", "document",
        resource_id=doc.id,
        resource_name=doc.original_name,
        detail={
            "operation": "move_category",
            "before": {"category_id": old_category_id},
            "after": {"category_id": doc.category_id},
        },
        request=request,
    )

    # Re-index with new category
    if os.path.exists(doc.file_path):
        category_name = doc.category.name if doc.category else None
        update_document_status(db, doc_id, "processing")
        from app.db.session import SessionLocal
        new_db = SessionLocal()
        try:
            rag_service.process_and_index_document(
                file_path=doc.file_path,
                file_type=doc.file_type,
                document_id=doc.id,
                document_name=doc.original_name,
                category_name=category_name,
            )
            update_document_status(new_db, doc_id, "completed")
        except Exception as e:
            update_document_status(new_db, doc_id, "failed", error_message=str(e)[:1000])
        finally:
            new_db.close()
    return {"code": 200, "message": "分类更新成功"}


@router.delete("/{doc_id}")
def delete_document_api(
    request: Request,
    doc_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("document:delete"))
):
    doc = get_document_by_id(db, doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="文档不存在")

    original_name = doc.original_name
    # Delete vectors
    rag_service.delete_document_vectors(doc_id)
    if delete_document(db, doc_id):
        log_audit(
            db, current_user, "delete", "document",
            resource_id=doc_id,
            resource_name=original_name,
            request=request,
        )
        return {"code": 200, "message": "删除成功"}
    raise HTTPException(status_code=500, detail="删除失败")


@router.post("/{doc_id}/reindex")
def reindex_document(
    doc_id: int,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("document:update"))
):
    doc = get_document_by_id(db, doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="文档不存在")
    if not os.path.exists(doc.file_path):
        raise HTTPException(status_code=400, detail="源文件不存在，无法重新索引")

    category_name = doc.category.name if doc.category else None
    update_document_status(db, doc_id, "processing")
    background_tasks.add_task(
        process_document_task, db, doc.id, doc.file_path, doc.file_type, doc.original_name, category_name
    )
    return {"code": 200, "message": "已开始重新索引"}


@router.get("/{doc_id}")
def get_document(
    doc_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("document:view"))
):
    doc = get_document_by_id(db, doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="文档不存在")
    return {"code": 200, "data": DocumentOut.model_validate(doc).model_dump()}


@router.get("/{doc_id}/preview")
def get_document_preview(
    doc_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("document:view"))
):
    """获取文档的浏览器预览数据（PDF/HTML/Markdown/Text）。"""
    doc = get_document_by_id(db, doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="文档不存在")

    preview = build_preview(doc)
    return {"code": 200, "data": PreviewOut.model_validate(preview).model_dump()}


@router.get("/{doc_id}/preview/file")
def get_document_preview_file(
    doc_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("document:view"))
):
    """直接返回文档原始文件流，用于 PDF iframe 预览或下载。"""
    from fastapi.responses import FileResponse

    doc = get_document_by_id(db, doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="文档不存在")

    file_path = doc.file_path
    if not file_path or not os.path.isabs(file_path):
        file_path = os.path.join(settings.UPLOAD_DIR, os.path.basename(doc.file_path or ""))

    if not os.path.exists(file_path):
        raise HTTPException(status_code=404, detail="源文件不存在或已丢失")

    media_type = "application/octet-stream"
    if doc.file_type == ".pdf":
        media_type = "application/pdf"
    elif doc.file_type == ".docx":
        media_type = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    elif doc.file_type == ".xlsx":
        media_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

    return FileResponse(
        path=file_path,
        filename=doc.original_name,
        media_type=media_type,
        content_disposition_type="inline",
    )


@router.get("/{doc_id}/wiki")
def get_document_wiki(
    doc_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("document:view"))
):
    """获取文档的 Wiki 内容。"""
    doc = get_document_by_id(db, doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="文档不存在")

    # 查找关联的 source WikiPage slug
    # 注意：sources 是 JSON 字段，不同数据库对 contains 支持不一致，改用 Python 过滤
    from app.db.models import WikiPage
    wiki_pages = (
        db.query(WikiPage)
        .filter(WikiPage.type == "source")
        .all()
    )
    wiki_page = next(
        (p for p in wiki_pages if p.sources and doc_id in p.sources),
        None,
    )

    return {
        "code": 200,
        "data": {
            "id": doc.id,
            "original_name": doc.original_name,
            "wiki_content": doc.wiki_content,
            "wiki_status": doc.wiki_status,
            "wiki_error_message": doc.wiki_error_message,
            "wiki_page_slug": wiki_page.slug if wiki_page else None,
        },
    }


@router.post("/{doc_id}/wiki/convert")
def convert_document_to_wiki(
    request: Request,
    doc_id: int,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("document:update"))
):
    """为历史文档触发 Wiki 转换。"""
    doc = get_document_by_id(db, doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="文档不存在")
    if not os.path.exists(doc.file_path):
        raise HTTPException(status_code=400, detail="源文件不存在或已丢失")

    background_tasks.add_task(generate_wiki_task, doc_id)

    log_audit(
        db, current_user, "update", "document",
        resource_id=doc.id,
        resource_name=doc.original_name,
        detail={"operation": "convert_to_wiki"},
        request=request,
    )
    return {"code": 200, "message": "Wiki 转换已启动"}


# === Category Routes ===

@router.get("/categories/tree")
def get_category_tree(
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("document:view"))
):
    cats = list_categories(db)
    return {"code": 200, "data": build_category_tree(cats)}


@router.get("/categories/list")
def get_category_list(
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("document:view"))
):
    cats = list_categories(db)
    return {"code": 200, "data": [{"id": c.id, "name": c.name, "parent_id": c.parent_id, "sort_order": c.sort_order} for c in cats]}


@router.post("/categories")
def create_category_api(
    request: Request,
    data: CategoryCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("document:create"))
):
    try:
        cat = create_category(db, name=data.name, parent_id=data.parent_id, sort_order=data.sort_order)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    log_audit(
        db, current_user, "create", "document_category",
        resource_id=cat.id,
        resource_name=cat.name,
        detail={"parent_id": cat.parent_id, "sort_order": cat.sort_order},
        request=request,
    )

    return {"code": 200, "message": "创建成功", "data": {"id": cat.id, "name": cat.name, "parent_id": cat.parent_id}}


@router.put("/categories/{cat_id}")
def update_category_api(
    request: Request,
    cat_id: int,
    data: CategoryBase,
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("document:update"))
):
    try:
        cat = update_category(db, cat_id, name=data.name, parent_id=data.parent_id, sort_order=data.sort_order)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if not cat:
        raise HTTPException(status_code=404, detail="分类不存在")

    log_audit(
        db, current_user, "update", "document_category",
        resource_id=cat.id,
        resource_name=cat.name,
        detail={
            "name": data.name,
            "parent_id": data.parent_id,
            "sort_order": data.sort_order,
        },
        request=request,
    )

    return {"code": 200, "message": "更新成功", "data": {"id": cat.id, "name": cat.name}}


@router.delete("/categories/{cat_id}")
def delete_category_api(
    request: Request,
    cat_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("document:delete"))
):
    cat = db.query(Category).filter(Category.id == cat_id).first()
    cat_name = cat.name if cat else None
    try:
        if delete_category(db, cat_id):
            log_audit(
                db, current_user, "delete", "document_category",
                resource_id=cat_id,
                resource_name=cat_name,
                request=request,
            )
            return {"code": 200, "message": "删除成功"}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    raise HTTPException(status_code=404, detail="分类不存在")


def process_document_task(db_session_factory, doc_id: int, file_path: str, file_type: str, original_name: str, category_name: Optional[str] = None):
    """Background task to parse and index document."""
    import traceback
    from app.db.session import SessionLocal
    db = SessionLocal()
    try:
        update_document_status(db, doc_id, "processing")
        chunk_count = rag_service.process_and_index_document(
            file_path=file_path,
            file_type=file_type,
            document_id=doc_id,
            document_name=original_name,
            category_name=category_name,
        )
        update_document_status(db, doc_id, "completed", chunk_count=chunk_count)
    except Exception as e:
        error_detail = f"{type(e).__name__}: {e}\n{traceback.format_exc()}"
        print(f"[DOCUMENT_TASK] Failed to process doc {doc_id}: {error_detail}")
        update_document_status(db, doc_id, "failed", error_message=str(e)[:1000])
    finally:
        db.close()
