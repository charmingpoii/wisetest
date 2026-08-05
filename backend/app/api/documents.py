from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Query, Form, Request
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.core.config import settings
from app.core.dependencies import check_permission
from app.db.models import User, Category, DocumentChunk
from app.services.document_service import (
    save_upload_file, create_document_record, list_documents,
    get_document_by_id, delete_document, update_document_status,
    create_category, update_category, delete_category, list_categories, build_category_tree
)
from app.services.preview_service import (
    PREVIEW_ARTIFACT_TOKEN_PURPOSE,
    build_preview,
    create_preview_token,
    validate_preview_token,
)
from app.services.rag_service import rag_service
from app.services.audit_service import log_audit
from app.services.job_service import enqueue_job
from app.schemas.document import (
    DocumentOut, CategoryCreate, CategoryBase, DocumentCategoryUpdate, PreviewOut,
    PreviewSessionOut, DocumentChunkOut, DocumentChunkContext,
)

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
        mime_type=file.content_type,
        storage_backend=settings.STORAGE_BACKEND,
        storage_key=filename,
    )
    if settings.STORAGE_BACKEND.lower() in {"s3", "minio"}:
        from app.services.storage_service import get_storage
        get_storage(settings.STORAGE_BACKEND).put_file(filename, file_path, file.content_type)
    doc = create_document_record(db, doc_in)

    enqueue_job(
        db, "document.index", {"document_id": doc.id},
        created_by=current_user.id, dedupe_key=f"document.index:{doc.id}",
    )
    if file_type not in {".png", ".jpg", ".jpeg", ".gif", ".webp", ".mp3", ".wav", ".m4a", ".mp4", ".webm", ".mov"}:
        enqueue_job(
            db, "document.wiki", {"document_id": doc.id},
            created_by=current_user.id, dedupe_key=f"document.wiki:{doc.id}",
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

    # Re-index asynchronously so moving a large document never blocks the request.
    update_document_status(db, doc_id, "pending")
    enqueue_job(
        db, "document.index", {"document_id": doc.id},
        created_by=current_user.id, dedupe_key=f"document.index:{doc.id}",
    )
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
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("document:update"))
):
    doc = get_document_by_id(db, doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="文档不存在")
    if (doc.storage_backend or "local") == "local":
        from app.services.storage_service import document_storage_key, get_storage
        try:
            if not get_storage("local").path(document_storage_key(doc)).exists():
                raise HTTPException(status_code=400, detail="Source file is unavailable")
        except ValueError:
            raise HTTPException(status_code=400, detail="Source file is unavailable")

    update_document_status(db, doc_id, "pending")
    enqueue_job(
        db, "document.index", {"document_id": doc.id},
        dedupe_key=f"document.index:{doc.id}",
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

    if doc.file_type.lower() in {".doc", ".xls"} and doc.preview_status != "completed":
        from app.services.preview_conversion_service import enqueue_preview_conversion
        enqueue_preview_conversion(db, doc)
    from app.services.storage_service import materialize_document
    with materialize_document(doc) as local_path:
        preview = build_preview(doc, local_path)
    return {"code": 200, "data": PreviewOut.model_validate(preview).model_dump()}


@router.post("/{doc_id}/preview/convert")
def request_document_preview_conversion(
    doc_id: int,
    force: bool = False,
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("document:view")),
):
    doc = get_document_by_id(db, doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    from app.services.preview_conversion_service import enqueue_preview_conversion
    try:
        enqueue_preview_conversion(db, doc, force=force)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"code": 200, "data": {"status": doc.preview_status}}


@router.post("/{doc_id}/preview-session")
def create_document_preview_session(
    doc_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("document:view")),
):
    if not settings.FEATURE_PREVIEW_V2:
        raise HTTPException(status_code=404, detail="Preview V2 is disabled")
    doc = get_document_by_id(db, doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    token, expires_at = create_preview_token(doc_id, current_user.id)
    data = PreviewSessionOut(
        token=token,
        expires_at=expires_at,
        file_url=f"/api/documents/{doc_id}/preview/file?token={token}",
    )
    return {"code": 200, "data": data.model_dump()}


@router.post("/{doc_id}/preview/artifact-session")
def create_document_preview_artifact_session(
    doc_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("document:view")),
):
    doc = get_document_by_id(db, doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    if doc.preview_status != "completed" or not doc.preview_storage_key:
        raise HTTPException(status_code=409, detail="Preview artifact is not ready")
    token, expires_at = create_preview_token(
        doc_id,
        current_user.id,
        purpose=PREVIEW_ARTIFACT_TOKEN_PURPOSE,
    )
    data = PreviewSessionOut(
        token=token,
        expires_at=expires_at,
        file_url=f"/api/documents/{doc_id}/preview/artifact?token={token}",
    )
    return {"code": 200, "data": data.model_dump()}


@router.get("/{doc_id}/preview/file")
def get_document_preview_file(
    doc_id: int,
    token: str = Query(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("document:view"))
):
    """直接返回文档原始文件流，用于 PDF iframe 预览或下载。"""
    from fastapi.responses import FileResponse, StreamingResponse

    doc = get_document_by_id(db, doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="文档不存在")

    if not validate_preview_token(token, doc_id, current_user.id):
        raise HTTPException(status_code=403, detail="Preview token is invalid or expired")

    media_type = doc.mime_type or "application/octet-stream"
    from app.services.storage_service import LocalStorage, document_storage_key, get_storage
    storage = get_storage(doc.storage_backend)
    key = document_storage_key(doc)
    if not isinstance(storage, LocalStorage):
        try:
            stored = storage.open(key)
        except Exception:
            raise HTTPException(status_code=404, detail="Source file is unavailable")
        from urllib.parse import quote
        headers = {"Content-Disposition": f"inline; filename*=UTF-8''{quote(doc.original_name)}"}
        return StreamingResponse(
            stored.body,
            media_type=stored.content_type or media_type,
            headers=headers,
        )

    try:
        file_path = storage.path(key)
    except (TypeError, ValueError):
        raise HTTPException(status_code=404, detail="Source file is unavailable")
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="Source file is unavailable")

    return FileResponse(
        path=file_path,
        filename=doc.original_name,
        media_type=media_type,
        content_disposition_type="inline",
    )


@router.get("/{doc_id}/preview/artifact")
def get_document_preview_artifact(
    doc_id: int,
    token: str = Query(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("document:view")),
):
    from fastapi.responses import FileResponse, StreamingResponse
    from app.services.preview_conversion_service import get_preview_artifact
    from app.services.storage_service import LocalStorage

    doc = get_document_by_id(db, doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    if not validate_preview_token(
        token,
        doc_id,
        current_user.id,
        purpose=PREVIEW_ARTIFACT_TOKEN_PURPOSE,
    ):
        raise HTTPException(status_code=403, detail="Preview artifact token is invalid or expired")
    try:
        storage, key = get_preview_artifact(doc)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Preview artifact is unavailable")
    if isinstance(storage, LocalStorage):
        path = storage.path(key)
        if not path.exists():
            raise HTTPException(status_code=404, detail="Preview artifact is unavailable")
        return FileResponse(path=path, media_type="application/pdf", content_disposition_type="inline")
    stored = storage.open(key)
    return StreamingResponse(stored.body, media_type=stored.content_type or "application/pdf")


@router.get("/{doc_id}/chunks")
def get_document_chunks(
    doc_id: int,
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    q: Optional[str] = None,
    page_number: Optional[int] = Query(None, ge=1),
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("document:view")),
):
    if not get_document_by_id(db, doc_id):
        raise HTTPException(status_code=404, detail="Document not found")
    query = db.query(DocumentChunk).filter(DocumentChunk.document_id == doc_id)
    if q:
        query = query.filter(DocumentChunk.content.ilike(f"%{q}%"))
    if page_number is not None:
        query = query.filter(DocumentChunk.page_number == page_number)
    total = query.count()
    items = query.order_by(DocumentChunk.ordinal).offset(skip).limit(limit).all()
    return {
        "code": 200,
        "data": {
            "total": total,
            "items": [DocumentChunkOut.model_validate(item).model_dump() for item in items],
        },
    }


@router.get("/{doc_id}/chunks/{chunk_key}/context")
def get_document_chunk_context(
    doc_id: int,
    chunk_key: str,
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("document:view")),
):
    current = db.query(DocumentChunk).filter(
        DocumentChunk.document_id == doc_id,
        DocumentChunk.chunk_key == chunk_key,
    ).first()
    if not current:
        raise HTTPException(status_code=404, detail="Chunk not found")
    previous = db.query(DocumentChunk).filter(
        DocumentChunk.document_id == doc_id,
        DocumentChunk.ordinal == current.ordinal - 1,
    ).first()
    next_chunk = db.query(DocumentChunk).filter(
        DocumentChunk.document_id == doc_id,
        DocumentChunk.ordinal == current.ordinal + 1,
    ).first()
    current.hit_count += 1
    db.commit()
    payload = DocumentChunkContext(previous=previous, current=current, next=next_chunk)
    return {"code": 200, "data": payload.model_dump()}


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
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("document:update"))
):
    """为历史文档触发 Wiki 转换。"""
    doc = get_document_by_id(db, doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="文档不存在")
    if (doc.storage_backend or "local") == "local":
        from app.services.storage_service import document_storage_key, get_storage
        try:
            if not get_storage("local").path(document_storage_key(doc)).exists():
                raise HTTPException(status_code=400, detail="Source file is unavailable")
        except ValueError:
            raise HTTPException(status_code=400, detail="Source file is unavailable")

    enqueue_job(
        db, "document.wiki", {"document_id": doc_id},
        dedupe_key=f"document.wiki:{doc_id}",
    )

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
