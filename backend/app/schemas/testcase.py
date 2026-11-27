from datetime import datetime
from typing import Optional, List, Any, Dict
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from typing import Annotated


# ==================== TestCaseOutline Schemas ====================

class TestCaseOutlineBase(BaseModel):
    title: str
    file_name: Optional[str] = None


class TestCaseOutlineCreate(TestCaseOutlineBase):
    supplement: Optional[str] = None
    category_ids: Optional[List[int]] = None
    use_rag: bool = False
    rule_template_id: Optional[int] = None
    skill_ids: Optional[List[int]] = None
    skill_bindings: Optional[List[Dict[str, Any]]] = None
    experiment_id: Optional[str] = None
    generation_version: Optional[str] = None


class TestCaseOutlineOut(TestCaseOutlineBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    has_source_file: bool = False
    has_result_file: bool = False
    content: Optional[str] = None
    supplement: Optional[str] = None
    status: str = "pending"
    total_scenes: int = 0
    generated_count: int = 0
    processed_scenes: int = 0
    # 实际生成了用例的测试点数（去重 scene_index），用于真实覆盖率展示
    covered_scenes: int = 0
    download_count: int = 0
    error_message: Optional[str] = None
    category_ids: Optional[List[int]] = None
    use_rag: bool = False
    rule_template_id: Optional[int] = None
    skill_ids: Optional[List[int]] = None
    skill_bindings: Optional[List[Dict[str, Any]]] = None
    experiment_id: Optional[str] = None
    generation_version: Optional[str] = None
    scenes: Optional[List[Any]] = None
    outline_revision: Optional[int] = None
    outline_confirmed_at: Optional[datetime] = None
    approval_status: str = "pending_review"
    reviewed_by: Optional[int] = None
    reviewed_at: Optional[datetime] = None
    created_by: Optional[int] = None
    created_at: datetime
    updated_at: datetime
    # LLM 用量与成本统计（运行时计算）
    llm_tokens: int = 0
    llm_cost_usd: int = 0  # 百万分之一美元
    latest_run_id: Optional[int] = None


class TestCaseOutlineList(BaseModel):
    total: int
    items: List[TestCaseOutlineOut]


# ==================== TestCase Schemas ====================

class StepItem(BaseModel):
    step_no: int
    action: str


# ==================== LLM Structured Output Schemas ====================

class SceneItem(BaseModel):
    scene: str
    requirement: Optional[str] = None
    module: Optional[str] = None
    iteration_version: Optional[str] = None


class SceneExtractOutput(BaseModel):
    scenes: List[SceneItem] = []


OutlineText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]


class OutlineDraftScene(BaseModel):
    scene: Annotated[OutlineText, Field(min_length=1)]
    requirement: Optional[OutlineText] = None
    module: Optional[OutlineText] = None
    iteration_version: Optional[OutlineText] = None


class OutlineConfirmation(BaseModel):
    revision: int = Field(ge=1)
    scenes: List[OutlineDraftScene] = Field(min_length=1, max_length=200)


class GeneratedTestCaseItem(BaseModel):
    requirement: Optional[str] = None
    module: Optional[str] = None
    title: str
    case_type: str = "测试用例"
    priority: str = "中"
    precondition: Optional[str] = None
    owner: Optional[str] = None
    steps: List[StepItem] = []
    expected_result: Optional[str] = None
    test_data: Optional[str] = None
    scene_index: int = 0


class TestCaseGenerateOutput(BaseModel):
    cases: List[GeneratedTestCaseItem] = []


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
    experiment_id: Optional[str] = None
    generation_version: Optional[str] = None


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
    experiment_id: Optional[str] = None
    generation_version: Optional[str] = None


class TestCaseOut(TestCaseBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    outline_id: Optional[int] = None
    scene_index: Optional[int] = None
    match_status: Optional[str] = None
    matched_by: Optional[str] = None
    approval_status: Optional[str] = None
    experiment_id: Optional[str] = None
    generation_version: Optional[str] = None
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
