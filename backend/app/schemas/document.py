from datetime import datetime
from typing import Optional, Dict, Any
from pydantic import BaseModel, ConfigDict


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


class DocumentOut(DocumentBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    filename: str
    file_path: str
    status: str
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
