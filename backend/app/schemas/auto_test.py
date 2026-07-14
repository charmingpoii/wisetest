from datetime import datetime
from typing import Optional
from pydantic import BaseModel, ConfigDict


class AutoTestReportBase(BaseModel):
    name: str
    source: str
    source_path: Optional[str] = None


class AutoTestReportCreate(AutoTestReportBase):
    pass


class AutoTestReportOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    source: str
    source_path: Optional[str] = None
    status: str
    total: int
    passed: int
    failed: int
    skipped: int
    scripts_path: Optional[str] = None
    report_path: Optional[str] = None
    report_md_path: Optional[str] = None
    error_message: Optional[str] = None
    created_by: Optional[int] = None
    created_at: datetime
    updated_at: datetime


class AutoTestReportList(BaseModel):
    total: int
    items: list[AutoTestReportOut]


class GenerateFromOpenAPIRequest(BaseModel):
    openapi_url: Optional[str] = None
    name: Optional[str] = None


class RunTestReportRequest(BaseModel):
    report_id: int
