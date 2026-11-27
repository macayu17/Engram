from datetime import datetime

from pydantic import BaseModel, Field, UUID4, field_validator


class ExternalIdModel(BaseModel):
    external_id: str = Field(min_length=1, max_length=255)

    @field_validator("external_id")
    @classmethod
    def strip_external_id(cls, value: str) -> str:
        stripped_value = value.strip()
        if not stripped_value:
            raise ValueError("External ID is required")
        return stripped_value


class UserCreate(ExternalIdModel):
    pass


class UserUpdate(ExternalIdModel):
    pass


class ServiceUserKeyCreate(ExternalIdModel):
    workspace_name: str = Field(min_length=1, max_length=120)
    key_name: str = Field(min_length=1, max_length=120)
    workspace_id: UUID4 | None = None

    @field_validator("workspace_name", "key_name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        stripped_value = value.strip()
        if not stripped_value:
            raise ValueError("Name is required")
        return stripped_value


class UserResponse(BaseModel):
    id: UUID4
    external_id: str
    created_at: datetime


class UserCreateResponse(UserResponse):
    api_key: str


class HostedProvisionResponse(UserCreateResponse):
    workspace_id: UUID4
    workspace_name: str
    role: str


class ApiKeyCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        stripped_value = value.strip()
        if not stripped_value:
            raise ValueError("Name is required")
        return stripped_value


class ApiKeyResponse(BaseModel):
    id: UUID4
    name: str
    created_at: datetime
    last_used_at: datetime | None


class ApiKeyCreateResponse(ApiKeyResponse):
    api_key: str


class UserConfigUpdate(BaseModel):
    max_memories_injected: int | None = Field(default=None, ge=1, le=20)
    max_memory_tokens: int | None = Field(default=None, ge=0, le=32768)
    retrieval_threshold: float | None = Field(default=None, ge=0, le=1)
    dedup_threshold: float | None = Field(default=None, ge=0, le=1)


class UsageValues(BaseModel):
    members: int
    memories: int
    retrievals: int


class WorkspaceUsageResponse(BaseModel):
    period_start: datetime
    members: int
    memories: int
    retrievals: int
    limits: UsageValues


class UserConfigResponse(BaseModel):
    max_memories_injected: int
    max_memory_tokens: int = 2048
    retrieval_threshold: float
    dedup_threshold: float


class UserProviderConfigUpdate(BaseModel):
    extraction_provider: str | None = Field(default=None, pattern="^(openai|gemini|ollama|anthropic)$")
    extraction_model: str | None = Field(default=None, min_length=1, max_length=120)
    openai_api_key: str | None = Field(default=None, max_length=512)
    gemini_api_key: str | None = Field(default=None, max_length=512)
    anthropic_api_key: str | None = Field(default=None, max_length=512)
    clear_openai_key: bool = Field(default=False)
    clear_gemini_key: bool = Field(default=False)
    clear_anthropic_key: bool = Field(default=False)


class UserProviderConfigResponse(BaseModel):
    extraction_provider: str
    extraction_model: str
    has_user_api_key: bool
    user_api_key_preview: str | None
