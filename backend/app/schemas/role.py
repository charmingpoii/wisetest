from datetime import datetime
from typing import Optional, List
from pydantic import BaseModel, ConfigDict, field_validator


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

    @field_validator('permission_ids', mode='before')
    @classmethod
    def filter_permission_ids(cls, v):
        """过滤掉前端 Tree 组件混入的菜单分组 key（如 'menu-1'），只保留真实权限 ID。"""
        if not isinstance(v, list):
            return v
        return [x for x in v if isinstance(x, int)]
