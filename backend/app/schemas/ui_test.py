from datetime import datetime
from typing import Any, Literal, Optional
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class UIScenarioCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=255)
    url: str = Field(min_length=1, max_length=2000)
    scenario_description: str = Field(min_length=1, max_length=10000)
    environment: dict[str, Any] = Field(default_factory=dict)
    auth_username: Optional[str] = Field(default=None, min_length=1, max_length=320)
    auth_password: Optional[str] = Field(default=None, min_length=1, max_length=1024)
    recipients: list[str] = Field(default_factory=list, max_length=50)

    @model_validator(mode="after")
    def validate_credentials(self):
        if bool(self.auth_username) != bool(self.auth_password):
            raise ValueError("auth_username and auth_password must be provided together")
        if self.auth_username:
            self.auth_username = self.auth_username.strip()
            if not self.auth_username:
                raise ValueError("auth_username must not be blank")
        return self

    @field_validator("url")
    @classmethod
    def validate_http_url(cls, value: str) -> str:
        parsed = urlparse(value.strip())
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("url must be an absolute http(s) URL")
        if parsed.username or parsed.password:
            raise ValueError("credentials in URL are not allowed")
        return value.strip()

    @field_validator("recipients")
    @classmethod
    def validate_recipients(cls, values: list[str]) -> list[str]:
        normalized = []
        for value in values:
            item = value.strip().lower()
            if item and ("@" not in item or item.startswith("@") or item.endswith("@")):
                raise ValueError("recipients must be email addresses")
            if item and item not in normalized:
                normalized.append(item)
        return normalized


class UIGenerationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    generator: Literal["builtin", "codex", "deepseek", "openai_compatible"] = "deepseek"
    model: Optional[str] = Field(default=None, max_length=100)


class UIScenarioUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    url: Optional[str] = Field(default=None, min_length=1, max_length=2000)
    scenario_description: Optional[str] = Field(default=None, min_length=1, max_length=10000)
    recipients: Optional[list[str]] = Field(default=None, max_length=50)
    auth_username: Optional[str] = Field(default=None, min_length=1, max_length=320)
    auth_password: Optional[str] = Field(default=None, min_length=1, max_length=1024)
    clear_credentials: bool = False

    @field_validator("name", "scenario_description")
    @classmethod
    def validate_non_blank_text(cls, value: Optional[str]) -> Optional[str]:
        if value is not None and not value.strip():
            raise ValueError("value must not be blank")
        return value.strip() if value is not None else value

    @field_validator("url")
    @classmethod
    def validate_http_url(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return value
        parsed = urlparse(value.strip())
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("url must be an absolute http(s) URL")
        if parsed.username or parsed.password:
            raise ValueError("credentials in URL are not allowed")
        return value.strip()

    @field_validator("recipients")
    @classmethod
    def validate_recipients(cls, values: Optional[list[str]]) -> Optional[list[str]]:
        if values is None:
            return values
        normalized = []
        for value in values:
            item = value.strip().lower()
            if item and ("@" not in item or item.startswith("@") or item.endswith("@")):
                raise ValueError("recipients must be email addresses")
            if item and item not in normalized:
                normalized.append(item)
        return normalized

    @model_validator(mode="after")
    def validate_credentials(self):
        fields = self.model_fields_set
        for field in ("name", "url", "scenario_description", "recipients"):
            if field in fields and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        credential_fields = {"auth_username", "auth_password"} & fields
        if credential_fields and credential_fields != {"auth_username", "auth_password"}:
            raise ValueError("auth_username and auth_password must be provided together")
        if credential_fields and not (self.auth_username and self.auth_password):
            raise ValueError("auth_username and auth_password must be non-empty")
        if credential_fields and self.clear_credentials:
            raise ValueError("credentials cannot be replaced and cleared together")
        if self.auth_username:
            self.auth_username = self.auth_username.strip()
            if not self.auth_username:
                raise ValueError("auth_username must not be blank")
        return self


class UICaseApproveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["approved", "rejected"]
    note: Optional[str] = Field(default=None, max_length=2000)


class UIBatchApproveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    case_version_ids: list[int] = Field(min_length=1)


class UIVersionUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    manifest: dict[str, Any]


class UIBaselineApproveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    artifact_path: Optional[str] = Field(default=None, max_length=1000)
    decision: Literal["approved", "rejected"] = "approved"
    viewport: dict[str, int] = Field(default_factory=lambda: {"width": 1440, "height": 900})
    locale: str = "zh-CN"
    timezone: str = "Asia/Shanghai"


class UIExecutionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scenario_id: int
    name: str = Field(min_length=1, max_length=255)
    case_version_ids: list[int] = Field(min_length=1)
    trigger: Literal["manual", "schedule"] = "manual"
    schedule: Optional[str] = Field(default=None, max_length=255)
    runner_config: dict[str, Any] = Field(default_factory=dict)
    notify: bool = True
    recipients: Optional[list[str]] = None

    @field_validator("recipients")
    @classmethod
    def validate_recipients(cls, values: Optional[list[str]]) -> Optional[list[str]]:
        if values is None:
            return values
        normalized = []
        for value in values:
            item = value.strip().lower()
            if item and ("@" not in item or item.startswith("@") or item.endswith("@")):
                raise ValueError("recipients must be email addresses")
            if item and item not in normalized:
                normalized.append(item)
        return normalized


class UICheckpointOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    step_index: int
    assertion_type: str
    expected: Optional[str]
    semantic_prompt: Optional[str]
    enabled: bool


class UIBaselineOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    checkpoint_id: int
    status: str
    viewport: dict[str, Any]
    locale: str
    timezone: str
    artifact_path: Optional[str]
    sha256: Optional[str]


class UIVersionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    case_id: int
    version_number: int
    status: str
    manifest: dict[str, Any]
    source_code: str
    validation_results: dict[str, Any]
    generator: Optional[str]
    model: Optional[str]
    checkpoints: list[UICheckpointOut] = Field(default_factory=list)
    baselines: list[UIBaselineOut] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class UICaseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    scenario_id: int
    title: str
    description: Optional[str]
    ordinal: int
    scenario_revision: int
    status: str
    approved_version_id: Optional[int]
    versions: list[UIVersionOut] = Field(default_factory=list)


class UIScenarioOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    url: str
    scenario_description: str
    status: str
    revision: int
    environment: dict[str, Any]
    has_credentials: bool
    recipients: list[str]
    cases: list[UICaseOut] = Field(default_factory=list)
    created_by: Optional[int]
    archived_by: Optional[int]
    archived_at: Optional[datetime]
    created_at: datetime
    updated_at: datetime


class UIExecutionCaseRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    case_version_id: Optional[int]
    status: str
    attempts: int
    duration_ms: int
    error_category: Optional[str]
    result: dict[str, Any]
    artifact_path: Optional[str]


class UIExecutionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    scenario_id: Optional[int]
    schedule_id: Optional[int]
    name: str
    case_version_ids: list[int]
    status: str
    trigger: str
    aggregate: dict[str, Any]
    report_path: Optional[str]
    report_url: Optional[str]
    notification_status: str
    case_runs: list[UIExecutionCaseRunOut] = Field(default_factory=list)
    started_at: Optional[datetime]
    finished_at: Optional[datetime]
    created_at: datetime
    updated_at: datetime


class UIScheduleCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scenario_id: int
    name: str = Field(min_length=1, max_length=255)
    case_version_ids: list[int] = Field(min_length=1)
    schedule: str = Field(min_length=1, max_length=255, description="@every 3600 or an ISO-8601 next-run time")
    timezone: str = "Asia/Shanghai"
    recipients: list[str] = Field(default_factory=list, max_length=50)
    enabled: bool = True

    @field_validator("recipients")
    @classmethod
    def validate_recipients(cls, values: list[str]) -> list[str]:
        normalized = []
        for value in values:
            item = value.strip().lower()
            if item and ("@" not in item or item.startswith("@") or item.endswith("@")):
                raise ValueError("recipients must be email addresses")
            if item and item not in normalized:
                normalized.append(item)
        return normalized


class UIScheduleUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    schedule: Optional[str] = Field(default=None, min_length=1, max_length=255)
    timezone: Optional[str] = Field(default=None, min_length=1, max_length=80)
    recipients: Optional[list[str]] = Field(default=None, max_length=50)
    enabled: Optional[bool] = None

    @field_validator("recipients")
    @classmethod
    def validate_recipients(cls, values: Optional[list[str]]) -> Optional[list[str]]:
        if values is None:
            return values
        normalized = []
        for value in values:
            item = value.strip().lower()
            if item and ("@" not in item or item.startswith("@") or item.endswith("@")):
                raise ValueError("recipients must be email addresses")
            if item and item not in normalized:
                normalized.append(item)
        return normalized


class UIScheduleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    # A schedule targets either a generated scenario revision or an imported
    # Playwright script version. Keep both representations in one list API.
    scenario_id: Optional[int] = None
    script_version_id: Optional[int] = None
    environment_profile_id: Optional[int] = None
    environment_profile_revision: Optional[int] = None
    name: str
    case_version_ids: list[int]
    runner_config: dict[str, Any] = Field(default_factory=dict)
    schedule: str
    interval_seconds: Optional[int]
    timezone: str
    recipients: list[str]
    enabled: bool
    next_run_at: Optional[datetime]
    archived_by: Optional[int]
    archived_at: Optional[datetime]
    last_task: Optional[dict[str, Any]] = None
    created_at: datetime
    updated_at: datetime
