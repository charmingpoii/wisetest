from datetime import datetime
from typing import Optional, List
from pydantic import BaseModel, ConfigDict


class SkillBase(BaseModel):
    name: str
    description: Optional[str] = None
    category: str = "general"
    content: str


class SkillCreate(SkillBase):
    pass


class SkillUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    category: Optional[str] = None
    content: Optional[str] = None
    is_active: Optional[bool] = None


class SkillOut(SkillBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    is_active: bool = True
    is_system: bool = False
    created_by: Optional[int] = None
    created_at: datetime
    updated_at: datetime


class SkillList(BaseModel):
    total: int
    items: List[SkillOut]
