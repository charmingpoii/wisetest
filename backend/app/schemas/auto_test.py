from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


DocumentType = Literal["openapi", "postman", "pytest"]
ClientType = Literal["httpx", "requests"]
AuthType = Literal["none", "bearer", "basic", "api_key", "custom_header"]


class NormalizedOperation(BaseModel):
    operation_key: str
    operation_id: Optional[str] = None
    group: str
    name: str
    method: str
    path: str
    description: Optional[str] = None
    parameters: list[dict[str, Any]] = Field(default_factory=list)
    request_body: Optional[dict[str, Any]] = None
    responses: dict[str, Any] = Field(default_factory=dict)
    examples: list[Any] = Field(default_factory=list)
    variables: list[str] = Field(default_factory=list)
    auth: list[dict[str, Any]] = Field(default_factory=list)


class AuthEnvironmentConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: AuthType = "none"
    token_env: Optional[str] = None
    username_env: Optional[str] = None
    password_env: Optional[str] = None
    api_key_env: Optional[str] = None
    header_name: Optional[str] = None
    header_value_env: Optional[str] = None

    @field_validator(
        "token_env",
        "username_env",
        "password_env",
        "api_key_env",
        "header_value_env",
    )
    @classmethod
    def validate_env_name(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return value
        import re

        if not re.fullmatch(r"[A-Z][A-Z0-9_]{0,63}", value):
            raise ValueError("环境变量名必须由大写字母、数字和下划线组成")
        return value

    @model_validator(mode="after")
    def validate_required_mapping(self):
        required = {
            "bearer": [self.token_env],
            "basic": [self.username_env, self.password_env],
            "api_key": [self.api_key_env, self.header_name],
            "custom_header": [self.header_name, self.header_value_env],
        }
        if self.type in required and any(not item for item in required[self.type]):
            raise ValueError("鉴权方式缺少环境变量或 Header 映射")
        return self


class CreateGenerationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    selected_operation_keys: list[str] = Field(min_length=1)
    client_type: ClientType = "httpx"
    auth_config: AuthEnvironmentConfig = Field(default_factory=AuthEnvironmentConfig)
    rule_template_id: int
    skill_ids: list[int] = Field(default_factory=list)
    supplement: Optional[str] = Field(default=None, max_length=5000)
    base_version_id: Optional[int] = None

    @field_validator("selected_operation_keys")
    @classmethod
    def unique_operation_keys(cls, value: list[str]) -> list[str]:
        if len(value) != len(set(value)):
            raise ValueError("接口选择中存在重复项")
        return value


class RegenerateRequest(BaseModel):
    selected_operation_keys: list[str] = Field(min_length=1)
    supplement: Optional[str] = Field(default=None, max_length=5000)


class ScriptFileChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str = Field(min_length=1, max_length=1000)
    content: str | None = Field(default=None, max_length=1048576)


class ScriptChangesetRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_source_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    changes: list[ScriptFileChange] = Field(min_length=1, max_length=100)
    description: Optional[str] = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def unique_paths(self):
        paths = [change.path.casefold() for change in self.changes]
        if len(paths) != len(set(paths)):
            raise ValueError("A changeset cannot modify the same path twice")
        return self


class ScriptExecutionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    environment_profile_id: int
    timeout_seconds: int = Field(default=300, ge=10, le=1800)


class ScriptExecutionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    project_id: int
    version_id: int
    environment_profile_id: int
    schedule_id: Optional[int] = None
    status: str
    timeout_seconds: int
    aggregate: dict[str, Any]
    result: dict[str, Any]
    artifact_path: Optional[str] = None
    error_category: Optional[str] = None
    started_at: Optional[datetime] = None
    finished_at: Optional[datetime] = None
    created_at: datetime


class AutoTestScheduleCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project_id: int
    version_id: int
    environment_profile_id: int
    name: str = Field(min_length=1, max_length=255)
    schedule: str = Field(pattern=r"^@every\s+\d+$", max_length=255)
    timezone: str = Field(default="Asia/Shanghai", min_length=1, max_length=80)
    timeout_seconds: int = Field(default=300, ge=10, le=1800)
    enabled: bool = True


class AutoTestScheduleUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    version_id: Optional[int] = None
    environment_profile_id: Optional[int] = None
    schedule: Optional[str] = Field(default=None, pattern=r"^@every\s+\d+$", max_length=255)
    timezone: Optional[str] = Field(default=None, min_length=1, max_length=80)
    timeout_seconds: Optional[int] = Field(default=None, ge=10, le=1800)
    enabled: Optional[bool] = None


class AutoTestScheduleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    project_id: int
    version_id: int
    environment_profile_id: int
    name: str
    schedule: str
    interval_seconds: int
    timezone: str
    timeout_seconds: int
    enabled: bool
    next_run_at: Optional[datetime] = None
    last_run_at: Optional[datetime] = None
    archived_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime


class AutomationMemoryInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    problem: str = Field(min_length=3, max_length=4000)
    strategy: str = Field(min_length=3, max_length=8000)


class AutomationMemoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    automation_type: str
    scope: str
    resource_type: str
    resource_id: int
    source_version_id: int
    source_execution_id: int
    problem: str
    strategy: str
    verification: dict[str, Any]
    vector_status: str
    published_at: Optional[datetime] = None
    created_at: datetime


class AIChangeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    prompt: str = Field(min_length=3, max_length=8000)


class AIFileChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str = Field(min_length=1, max_length=1000)
    content: str | None = Field(default=None, max_length=1048576)
    reason: str = Field(min_length=1, max_length=1000)


class AIChangeProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")
    explanation: str = Field(min_length=1, max_length=4000)
    changes: list[AIFileChange] = Field(min_length=1, max_length=30)


class AIChangeProposalOut(AIChangeProposal):
    expected_source_hash: str
    validation: dict[str, Any]
    memories_used: list[int] = Field(default_factory=list)


class AutoTestProjectOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    document_type: DocumentType
    source_name: str
    source_size: int
    operation_count: int
    parse_warnings: list[dict[str, Any]] = Field(default_factory=list)
    auth_schemes: list[dict[str, Any]] = Field(default_factory=list)
    operations: list[NormalizedOperation] = Field(default_factory=list)
    latest_version_id: Optional[int] = None
    latest_version_number: Optional[int] = None
    latest_status: Optional[str] = None
    latest_validation_status: Optional[str] = None
    created_by: Optional[int] = None
    created_at: datetime
    updated_at: datetime


class AutoTestProjectList(BaseModel):
    total: int
    items: list[AutoTestProjectOut]


class GenerationVersionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    project_id: int
    version_number: int
    status: str
    selected_operation_keys: list[str]
    regenerate_operation_keys: list[str] = Field(default_factory=list)
    client_type: ClientType
    auth_config: dict[str, Any]
    rule_template_id: Optional[int] = None
    rule_snapshot: Optional[dict[str, Any]] = None
    skill_ids: list[int] = Field(default_factory=list)
    skill_snapshots: list[dict[str, Any]] = Field(default_factory=list)
    supplement: Optional[str] = None
    base_version_id: Optional[int] = None
    generation_manifest: Optional[dict[str, Any]] = None
    validation_results: Optional[dict[str, Any]] = None
    operation_count: int
    test_count: int
    warning_count: int
    error_message: Optional[str] = None
    created_by: Optional[int] = None
    created_at: datetime
    updated_at: datetime


class VersionList(BaseModel):
    total: int
    items: list[GenerationVersionOut]


class FilePreviewOut(BaseModel):
    id: str
    path: str
    language: str
    size: int
    content: str


class TestScenario(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    operation_key: str
    inputs: dict[str, Any] = Field(default_factory=dict)
    expected_status: int = Field(ge=100, le=599)
    assertions: list[str] = Field(min_length=1)


class TestPlanBatch(BaseModel):
    scenarios: list[TestScenario] = Field(min_length=1)
