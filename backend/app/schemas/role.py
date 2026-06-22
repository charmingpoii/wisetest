from datetime import datetime
from typing import Optional, List
from pydantic import BaseModel, ConfigDict


class PermissionBase(BaseModel):
    code: str
    name: str
    description: Optional[str] = None
    menu_id: Optional[int] = None
    action: str


class PermissionOut(PermissionBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    created_at: datetime


class RoleBase(BaseModel):
    name: str
    description: Optional[str] = None


class RoleCreate(RoleBase):
    permission_ids: List[int] = []


class RoleUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    permission_ids: Optional[List[int]] = None


class RoleOut(RoleBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    is_system: bool
    created_at: datetime
    updated_at: datetime
    permissions: List[PermissionOut] = []


class RoleList(BaseModel):
    total: int
    items: List[RoleOut]


class RoleAssignPermission(BaseModel):
    permission_ids: List[int]
