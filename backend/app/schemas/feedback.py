from datetime import datetime
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


EvaluationTarget = Literal["document", "chunk", "wiki_page", "chat_history"]


class EvaluationCreate(BaseModel):
    target_type: EvaluationTarget
    target_key: str = Field(min_length=1, max_length=255)
    rating: Optional[int] = Field(None, ge=1, le=5)
    vote: Optional[int] = None
    tags: List[str] = Field(default_factory=list, max_length=10)
    comment: Optional[str] = Field(None, max_length=4000)

    @field_validator("vote")
    @classmethod
    def validate_vote(cls, value):
        if value not in (None, -1, 1):
            raise ValueError("vote must be -1 or 1")
        return value

    @model_validator(mode="after")
    def require_feedback_value(self):
        if self.rating is None and self.vote is None and not self.tags and not self.comment:
            raise ValueError("at least one feedback field is required")
        return self


class EvaluationUpdate(BaseModel):
    rating: Optional[int] = Field(None, ge=1, le=5)
    vote: Optional[int] = None
    tags: Optional[List[str]] = Field(None, max_length=10)
    comment: Optional[str] = Field(None, max_length=4000)

    @field_validator("vote")
    @classmethod
    def validate_vote(cls, value):
        if value not in (None, -1, 1):
            raise ValueError("vote must be -1 or 1")
        return value


class EvaluationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    target_type: str
    target_key: str
    user_id: int
    author: Dict[str, Optional[str]]
    rating: Optional[int] = None
    vote: Optional[int] = None
    tags: List[str] = Field(default_factory=list)
    comment: Optional[str] = None
    context_snapshot: Optional[Dict[str, Any]] = None
    is_active: bool
    negative_status: str
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class EvaluationSummary(BaseModel):
    total: int
    rating_count: int
    average_rating: Optional[float] = None
    up_count: int
    down_count: int
    tag_counts: Dict[str, int] = Field(default_factory=dict)


class NegativeStatusUpdate(BaseModel):
    status: Literal["open", "reviewing", "resolved", "ignored"]
