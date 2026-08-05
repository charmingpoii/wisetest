from datetime import datetime
from typing import Optional, List, Any, Dict
from pydantic import BaseModel, ConfigDict


class RuleTemplateBase(BaseModel):
    name: str
    description: Optional[str] = None


class RuleTemplateCreate(RuleTemplateBase):
    visibility: str = "private"
    purpose: str = "testcase"
    content: Optional[str] = None
    execution_config: Optional[Dict[str, Any]] = None


class RuleTemplateUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    visibility: Optional[str] = None
    purpose: Optional[str] = None
    content: Optional[str] = None
    execution_config: Optional[Dict[str, Any]] = None


class RuleTemplateOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    description: Optional[str] = None
    file_name: str
    file_path: str
    file_size: int
    content: Optional[str] = None
    execution_config: Optional[Dict[str, Any]] = None
    config_version: int = 1
    purpose: str = "testcase"
    visibility: str
    is_builtin: bool = False
    created_by: Optional[int] = None
    is_active: bool
    created_at: datetime
    updated_at: datetime


class RuleTemplateList(BaseModel):
    total: int
    items: List[RuleTemplateOut]


class SetDefaultTemplateRequest(BaseModel):
    template_id: Optional[int] = None
