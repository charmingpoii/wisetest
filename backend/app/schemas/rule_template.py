from datetime import datetime
from typing import Optional, List
from pydantic import BaseModel, ConfigDict


class RuleTemplateBase(BaseModel):
    name: str
    description: Optional[str] = None


class RuleTemplateCreate(RuleTemplateBase):
    visibility: str = "private"


class RuleTemplateUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    visibility: Optional[str] = None


class RuleTemplateOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    description: Optional[str] = None
    file_name: str
    file_path: str
    file_size: int
    content: Optional[str] = None
    visibility: str
    created_by: Optional[int] = None
    is_active: bool
    created_at: datetime
    updated_at: datetime


class RuleTemplateList(BaseModel):
    total: int
    items: List[RuleTemplateOut]


class SetDefaultTemplateRequest(BaseModel):
    template_id: Optional[int] = None
