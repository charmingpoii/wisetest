from datetime import datetime
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator


class WikiNoteCreate(BaseModel):
    page_id: int
    note_type: Literal["page", "highlight", "comment"] = "page"
    content: str = Field(default="", max_length=20000)
    visibility: Literal["private", "public"] = "private"
    color: Optional[str] = Field(None, max_length=30)
    tags: List[str] = Field(default_factory=list, max_length=20)
    anchor: Optional[Dict[str, Any]] = None

    @model_validator(mode="after")
    def validate_anchor(self):
        if self.note_type in {"highlight", "comment"} and not self.anchor:
            raise ValueError("an anchor is required for highlights and comments")
        return self


class WikiNoteUpdate(BaseModel):
    content: Optional[str] = Field(None, max_length=20000)
    visibility: Optional[Literal["private", "public"]] = None
    color: Optional[str] = Field(None, max_length=30)
    tags: Optional[List[str]] = Field(None, max_length=20)
    anchor: Optional[Dict[str, Any]] = None


class WikiNoteRebind(BaseModel):
    anchor: Dict[str, Any]


class WikiNoteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    page_id: Optional[int] = None
    document_id: Optional[int] = None
    user_id: int
    author: Dict[str, Optional[str]]
    note_type: str
    content: str
    visibility: str
    color: Optional[str] = None
    tags: List[str] = Field(default_factory=list)
    anchor: Optional[Dict[str, Any]] = None
    page_content_hash: Optional[str] = None
    document_content_hash: Optional[str] = None
    anchor_status: str
    index_status: str
    index_error: Optional[str] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class DocumentNoteCreate(BaseModel):
    note_type: Literal["page", "highlight", "comment"] = "page"
    content: str = Field(default="", max_length=20000)
    visibility: Literal["private", "public"] = "private"
    color: Optional[str] = Field(None, max_length=30)
    tags: List[str] = Field(default_factory=list, max_length=20)
    anchor: Optional[Dict[str, Any]] = None

    @model_validator(mode="after")
    def validate_anchor(self):
        if self.note_type in {"highlight", "comment"} and not self.anchor:
            raise ValueError("an anchor is required for highlights and comments")
        return self
