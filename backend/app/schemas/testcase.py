from datetime import datetime
from typing import Optional, List, Any
from pydantic import BaseModel, ConfigDict


# ==================== TestCaseOutline Schemas ====================

class TestCaseOutlineBase(BaseModel):
    title: str
    file_name: Optional[str] = None


class TestCaseOutlineCreate(TestCaseOutlineBase):
    pass


class TestCaseOutlineOut(TestCaseOutlineBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    file_path: Optional[str] = None
    result_file_path: Optional[str] = None
    content: Optional[str] = None
    supplement: Optional[str] = None
    status: str = "pending"
    total_scenes: int = 0
    generated_count: int = 0
    error_message: Optional[str] = None
    category_ids: Optional[List[int]] = None
    use_rag: bool = False
    rule_template_id: Optional[int] = None
    skill_ids: Optional[List[int]] = None
    scenes: Optional[List[Any]] = None
    approval_status: str = "pending_review"
    reviewed_by: Optional[int] = None
    reviewed_at: Optional[datetime] = None
    created_by: Optional[int] = None
    created_at: datetime
    updated_at: datetime


class TestCaseOutlineList(BaseModel):
    total: int
    items: List[TestCaseOutlineOut]


# ==================== TestCase Schemas ====================

class StepItem(BaseModel):
    step_no: int
    action: str


class TestCaseBase(BaseModel):
    title: str
    requirement: Optional[str] = None
    module: Optional[str] = None
    case_type: str = "测试用例"
    priority: str = "中"
    precondition: Optional[str] = None
    owner: Optional[str] = None
    steps: List[StepItem] = []
    expected_result: Optional[str] = None
    test_data: Optional[str] = None
    status: str = "草稿"


class TestCaseCreate(TestCaseBase):
    outline_id: Optional[int] = None
    scene_index: Optional[int] = None
    match_status: Optional[str] = "unmatched"
    matched_by: Optional[str] = "ai"
    approval_status: Optional[str] = "pending"


class TestCaseUpdate(BaseModel):
    title: Optional[str] = None
    requirement: Optional[str] = None
    module: Optional[str] = None
    case_type: Optional[str] = None
    priority: Optional[str] = None
    precondition: Optional[str] = None
    owner: Optional[str] = None
    steps: Optional[List[StepItem]] = None
    expected_result: Optional[str] = None
    test_data: Optional[str] = None
    status: Optional[str] = None
    scene_index: Optional[int] = None
    match_status: Optional[str] = None
    matched_by: Optional[str] = None
    approval_status: Optional[str] = None


class TestCaseOut(TestCaseBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    outline_id: Optional[int] = None
    scene_index: Optional[int] = None
    match_status: Optional[str] = None
    matched_by: Optional[str] = None
    approval_status: Optional[str] = None
    created_by: Optional[int] = None
    created_at: datetime
    updated_at: datetime


class TestCaseList(BaseModel):
    total: int
    items: List[TestCaseOut]


# ==================== Generation Request/Response ====================

class GenerateTestCasesRequest(BaseModel):
    outline_id: int


class GenerateTestCasesResponse(BaseModel):
    outline_id: int
    status: str
    message: str
    generated_count: int = 0
