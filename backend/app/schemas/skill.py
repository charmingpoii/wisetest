from datetime import datetime
from typing import Optional, List, Any, Dict
from pydantic import BaseModel, ConfigDict


class SkillBase(BaseModel):
    name: str
    description: Optional[str] = None
    category: str = "general"
    content: str
    visibility: str = "private"
    purpose: str = "testcase"
    execution_config: Optional[Dict[str, Any]] = None


class SkillCreate(SkillBase):
    pass


class SkillUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    category: Optional[str] = None
    content: Optional[str] = None
    is_active: Optional[bool] = None
    visibility: Optional[str] = None
    purpose: Optional[str] = None
    execution_config: Optional[Dict[str, Any]] = None


class SkillOut(SkillBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    is_active: bool = True
    is_system: bool = False
    is_builtin: bool = False
    created_by: Optional[int] = None
    config_version: int = 1
    created_at: datetime
    updated_at: datetime


class SkillList(BaseModel):
    total: int
    items: List[SkillOut]
