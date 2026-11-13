import re
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator, model_validator


RESERVED_VARIABLES = {"PATH", "HOME", "USER", "SHELL", "NODE_OPTIONS", "NODE_PATH", "LD_PRELOAD", "LD_LIBRARY_PATH", "BASH_ENV", "ENV", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY", "SSL_CERT_FILE", "NODE_EXTRA_CA_CERTS"}


def validate_variable_names(values):
    for name in values:
        if not re.fullmatch(r"[A-Z][A-Z0-9_]{0,99}", name) or name in RESERVED_VARIABLES or name.startswith(("NPM_", "npm_", "PLAYWRIGHT_", "UI_TEST_", "DOCKER_")):
            raise ValueError("Environment variable name is invalid or reserved")
    return values


class EnvironmentInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=4000)
    variables: dict[str, str] = Field(default_factory=dict, max_length=100)
    secrets: dict[str, SecretStr] = Field(default_factory=dict, max_length=100)
    remove_secrets: list[str] = Field(default_factory=list, max_length=100)
    allowed_hosts: list[str] = Field(min_length=1, max_length=50)

    @field_validator("name")
    @classmethod
    def nonblank(cls, value):
        if not value.strip():
            raise ValueError("Name must not be blank")
        return value.strip()

    @field_validator("variables", "secrets", "remove_secrets")
    @classmethod
    def variable_names(cls, values):
        validate_variable_names(values)
        if isinstance(values, dict) and any(len(v.get_secret_value() if isinstance(v, SecretStr) else v) > 8192 for v in values.values()):
            raise ValueError("Environment value exceeds limit")
        return values

    @field_validator("allowed_hosts")
    @classmethod
    def hosts(cls, values):
        result = []
        for host in values:
            host = host.strip().lower().rstrip(".")
            if not re.fullmatch(r"[a-z0-9](?:[a-z0-9.-]{0,251}[a-z0-9])?", host) or ".." in host:
                raise ValueError("Use explicit hostnames without scheme, port or wildcard")
            result.append(host)
        return sorted(set(result))

    @model_validator(mode="after")
    def disjoint(self):
        if set(self.variables) & set(self.secrets) or set(self.remove_secrets) & set(self.secrets):
            raise ValueError("Variable and secret names conflict")
        return self


class EnvironmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    description: str | None
    variables: dict[str, str]
    secret_names: list[str]
    allowed_hosts: list[str]
    revision: int
    archived_at: datetime | None


class ScriptVersionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    asset_id: int
    version_number: int
    source_type: Literal["single_spec", "playwright_project"]
    execution_mode: Literal["standard", "pre_submit"] = "standard"
    status: str
    entrypoint: str
    config_path: str | None
    source_hash: str
    dependency_lock_hash: str | None
    validation_results: dict
    file_manifest: list[dict]
    created_at: datetime


class ScriptAssetOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    description: str | None
    source_type: str
    status: str
    approved_version_id: int | None
    archived_at: datetime | None
    versions: list[ScriptVersionOut]


class SourceInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: str = Field(min_length=1, max_length=1048576)


class SourceChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str = Field(min_length=1, max_length=1000)
    content: str | None = Field(default=None, max_length=1048576)


class SourceChangesetInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_source_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    changes: list[SourceChange] = Field(min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def unique_paths(self):
        paths = [change.path.casefold() for change in self.changes]
        if len(paths) != len(set(paths)):
            raise ValueError("A changeset cannot modify the same path twice")
        return self


class ScriptApprovalInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["approved", "rejected"]


class ScriptRunInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    environment_profile_id: int
    timeout_seconds: int = Field(default=300, ge=10, le=1800)
    retries: int = Field(default=1, ge=0, le=3)
    notify: bool = False
    recipients: list[str] = Field(default_factory=list, max_length=50)

    @field_validator("recipients")
    @classmethod
    def valid_recipients(cls, values):
        normalized = []
        for value in values:
            item = value.strip().lower()
            if item and ("@" not in item or item.startswith("@") or item.endswith("@")):
                raise ValueError("recipients must be email addresses")
            if item and item not in normalized:
                normalized.append(item)
        return normalized


class ScriptScheduleInput(ScriptRunInput):
    name: str = Field(min_length=1, max_length=255)
    schedule: str = Field(min_length=1, max_length=100)
    timezone: str = "Asia/Shanghai"
    enabled: bool = True
    recipients: list[str] = Field(default_factory=list, max_length=50)

    @field_validator("recipients")
    @classmethod
    def valid_recipients(cls, values):
        normalized = []
        for value in values:
            item = value.strip().lower()
            if item and ("@" not in item or item.startswith("@") or item.endswith("@")):
                raise ValueError("recipients must be email addresses")
            if item and item not in normalized:
                normalized.append(item)
        return normalized


class ScriptAIChangeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    prompt: str = Field(min_length=3, max_length=8000)


class ScriptAIFileChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str = Field(min_length=1, max_length=1000)
    content: str | None = Field(default=None, max_length=1048576)
    reason: str = Field(min_length=1, max_length=1000)


class ScriptAIChangeProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")
    explanation: str = Field(min_length=1, max_length=4000)
    changes: list[ScriptAIFileChange] = Field(min_length=1, max_length=30)


class ScriptAIChangeProposalOut(ScriptAIChangeProposal):
    expected_source_hash: str
    validation: dict[str, Any]
    memories_used: list[int] = Field(default_factory=list)


class ScriptMemoryInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    problem: str = Field(min_length=3, max_length=4000)
    strategy: str = Field(min_length=3, max_length=8000)


class ScriptMemoryOut(BaseModel):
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
    published_at: datetime | None = None
    created_at: datetime
