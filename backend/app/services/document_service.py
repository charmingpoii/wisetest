import os
import shutil
import uuid
from typing import Optional, List
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.models import Document, Category, WikiPage, WikiLink
from app.schemas.document import DocumentCreate, DocumentOut, DocumentList


def get_document_by_id(db: Session, doc_id: int) -> Optional[Document]:
    return db.query(Document).filter(Document.id == doc_id).first()


def create_document_record(db: Session, doc_in: DocumentCreate) -> Document:
    db_doc = Document(
        filename=doc_in.filename,
        original_name=doc_in.original_name,
        file_path=doc_in.file_path,
        file_type=doc_in.file_type,
        file_size=doc_in.file_size,
        status="pending",
        uploaded_by=doc_in.uploaded_by,
        category_id=doc_in.category_id,
    )
    db.add(db_doc)
    db.commit()
    db.refresh(db_doc)
    return db_doc


def update_document_status(
    db: Session,
    doc_id: int,
    status: str,
    chunk_count: Optional[int] = None,
    error_message: Optional[str] = None,
    meta_info: Optional[dict] = None
) -> Optional[Document]:
    doc = get_document_by_id(db, doc_id)
    if not doc:
        return None
    doc.status = status
    if chunk_count is not None:
        doc.chunk_count = chunk_count
    if error_message is not None:
        doc.error_message = error_message
    if meta_info is not None:
        doc.meta_info = meta_info
    db.commit()
    db.refresh(doc)
    return doc


def update_document_wiki(
    db: Session,
    doc_id: int,
    wiki_content: Optional[str] = None,
    status: Optional[str] = None,
    error_message: Optional[str] = None,
) -> Optional[Document]:
    """Update wiki-related fields for a document."""
    doc = get_document_by_id(db, doc_id)
    if not doc:
        return None
    if wiki_content is not None:
        doc.wiki_content = wiki_content
    if status is not None:
        doc.wiki_status = status
    if error_message is not None:
        doc.wiki_error_message = error_message
    db.commit()
    db.refresh(doc)
    return doc


def delete_document(db: Session, doc_id: int) -> bool:
    doc = get_document_by_id(db, doc_id)
    if not doc:
        return False
    # Delete associated wiki source page and its links
    try:
        source_pages = (
            db.query(WikiPage)
            .filter(WikiPage.type == "source")
            .all()
        )
        source_page = next(
            (p for p in source_pages if p.sources and doc_id in p.sources),
            None,
        )
        if source_page:
            db.query(WikiLink).filter(
                (WikiLink.source_id == source_page.id)
                | (WikiLink.target_id == source_page.id)
            ).delete(synchronize_session=False)
            db.delete(source_page)
    except Exception:
        pass
    # Delete physical file
    try:
        if os.path.exists(doc.file_path):
            os.remove(doc.file_path)
    except Exception:
        pass
    db.delete(doc)
    db.commit()
    return True


def list_documents(
    db: Session,
    skip: int = 0,
    limit: int = 20,
    status: Optional[str] = None,
    keyword: Optional[str] = None,
    category_id: Optional[int] = None
) -> DocumentList:
    query = db.query(Document)
    if status:
        query = query.filter(Document.status == status)
    if keyword:
        query = query.filter(Document.original_name.ilike(f"%{keyword}%"))
    if category_id is not None:
        query = query.filter(Document.category_id == category_id)
    total = query.count()
    items = query.order_by(Document.created_at.desc()).offset(skip).limit(limit).all()
    # Attach category_name for output
    result_items = []
    for d in items:
        d.category_name = d.category.name if d.category else None
        result_items.append(DocumentOut.model_validate(d))
    return DocumentList(total=total, items=result_items)


def save_upload_file(upload_file, filename: Optional[str] = None) -> tuple:
    """Save uploaded file to disk, return (filename, file_path, file_size, file_type)"""
    os.makedirs(settings.UPLOAD_DIR, exist_ok=True)

    ext = os.path.splitext(upload_file.filename)[1].lower()
    if ext not in settings.ALLOWED_EXTENSIONS:
        raise ValueError(f"不支持的文件格式: {ext}")

    if not filename:
        filename = f"{uuid.uuid4().hex}{ext}"
    file_path = os.path.join(settings.UPLOAD_DIR, filename)

    with open(file_path, "wb") as f:
        shutil.copyfileobj(upload_file.file, f)

    file_size = os.path.getsize(file_path)
    if file_size > settings.MAX_UPLOAD_SIZE:
        os.remove(file_path)
        raise ValueError(f"文件大小超过限制 ({settings.MAX_UPLOAD_SIZE // 1024 // 1024}MB)")

    return filename, file_path, file_size, ext


# === Category CRUD ===

def get_category_by_id(db: Session, cat_id: int) -> Optional[Category]:
    return db.query(Category).filter(Category.id == cat_id).first()


def create_category(db: Session, name: str, parent_id: Optional[int] = None, sort_order: int = 0) -> Category:
    # 同一父分类下名称唯一（不区分大小写）
    existing = db.query(Category).filter(
        Category.parent_id == parent_id,
        Category.name.ilike(name.strip()),
    ).first()
    if existing:
        raise ValueError("该父分类下已存在同名分类")

    cat = Category(name=name, parent_id=parent_id, sort_order=sort_order)
    db.add(cat)
    db.commit()
    db.refresh(cat)
    return cat


def update_category(db: Session, cat_id: int, name: Optional[str] = None, parent_id: Optional[int] = None, sort_order: Optional[int] = None) -> Optional[Category]:
    cat = get_category_by_id(db, cat_id)
    if not cat:
        return None

    # 如果要修改父级，检查是否会形成循环
    if parent_id is not None and parent_id == cat_id:
        raise ValueError("不能将分类的上级设置为自己")

    # 名称变更时检查同父级唯一性
    if name is not None:
        new_name = name.strip()
        effective_parent_id = parent_id if parent_id is not None else cat.parent_id
        existing = db.query(Category).filter(
            Category.id != cat_id,
            Category.parent_id == effective_parent_id,
            Category.name.ilike(new_name),
        ).first()
        if existing:
            raise ValueError("该父分类下已存在同名分类")
        cat.name = new_name

    if parent_id is not None:
        cat.parent_id = parent_id
    if sort_order is not None:
        cat.sort_order = sort_order
    db.commit()
    db.refresh(cat)
    return cat


def delete_category(db: Session, cat_id: int) -> bool:
    cat = get_category_by_id(db, cat_id)
    if not cat:
        return False
    # Check if category has documents
    doc_count = db.query(Document).filter(Document.category_id == cat_id).count()
    if doc_count > 0:
        raise ValueError("该分类下存在文档，无法删除")
    db.delete(cat)
    db.commit()
    return True


def list_categories(db: Session) -> List[Category]:
    return db.query(Category).order_by(Category.sort_order.asc(), Category.created_at.asc()).all()


def build_category_tree(categories: List[Category]) -> List[dict]:
    """Build nested category tree from flat list."""
    cat_map = {c.id: {"id": c.id, "name": c.name, "parent_id": c.parent_id, "sort_order": c.sort_order, "children": []} for c in categories}
    roots = []
    for c in categories:
        node = cat_map[c.id]
        if c.parent_id and c.parent_id in cat_map:
            cat_map[c.parent_id]["children"].append(node)
        else:
            roots.append(node)
    return roots
