from datetime import datetime
from typing import Optional, Dict, Any, List
from pydantic import BaseModel, ConfigDict, Field


class CategoryBase(BaseModel):
    name: str
    parent_id: Optional[int] = None
    sort_order: int = 0


class CategoryCreate(CategoryBase):
    pass


class CategoryOut(CategoryBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime
    updated_at: datetime


class DocumentBase(BaseModel):
    original_name: str
    file_type: str
    file_size: int
    category_id: Optional[int] = None


class DocumentCreate(DocumentBase):
    filename: str
    file_path: str
    uploaded_by: Optional[int] = None
    mime_type: Optional[str] = None
    storage_backend: str = "local"
    storage_key: Optional[str] = None


class DocumentOut(DocumentBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    filename: str
    has_file: bool = False
    status: str
    mime_type: Optional[str] = None
    page_count: Optional[int] = None
    storage_backend: str = "local"
    parse_status: str = "pending"
    parse_error: Optional[str] = None
    index_status: str = "pending"
    index_error: Optional[str] = None
    preview_status: str = "not_required"
    preview_error: Optional[str] = None
    preview_mime_type: Optional[str] = None
    chunk_count: int
    meta_info: Optional[Dict[str, Any]] = None
    wiki_content: Optional[str] = None
    wiki_status: Optional[str] = None
    wiki_error_message: Optional[str] = None
    category_name: Optional[str] = None
    uploaded_by: Optional[int] = None
    error_message: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class DocumentCategoryUpdate(BaseModel):
    category_id: Optional[int] = None


class DocumentList(BaseModel):
    total: int
    items: list


class PreviewOut(BaseModel):
    preview_type: str
    url: Optional[str] = None
    html: Optional[str] = None
    content: Optional[str] = None
    message: Optional[str] = None
    status: Optional[str] = None
    artifact_url: Optional[str] = None


class PreviewSessionOut(BaseModel):
    token: str
    expires_at: datetime
    file_url: str


class DocumentChunkOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    chunk_key: str
    document_id: int
    ordinal: int
    page_number: Optional[int] = None
    source_start: Optional[int] = None
    source_end: Optional[int] = None
    content: str
    content_hash: str
    hit_count: int = 0
    meta_info: Dict[str, Any] = Field(default_factory=dict)


class DocumentChunkList(BaseModel):
    total: int
    items: List[DocumentChunkOut]


class DocumentChunkContext(BaseModel):
    previous: Optional[DocumentChunkOut] = None
    current: DocumentChunkOut
    next: Optional[DocumentChunkOut] = None
