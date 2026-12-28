from datetime import datetime
import re

from pydantic import BaseModel, Field, field_validator

EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _normalize_email(value: str) -> str:
    cleaned = value.strip().lower()
    if not EMAIL_REGEX.match(cleaned) or len(cleaned) > 320:
        raise ValueError("Enter a valid email address.")
    return cleaned


def _validate_strong_password(value: str) -> str:
    if len(value) < 8:
        raise ValueError("Password must be at least 8 characters long.")
    if len(value) > 128:
        raise ValueError("Password must be 128 characters or fewer.")
    if not any(ch.isupper() for ch in value):
        raise ValueError("Password must include at least one uppercase letter.")
    if not any(ch.islower() for ch in value):
        raise ValueError("Password must include at least one lowercase letter.")
    if not any(ch.isdigit() for ch in value):
        raise ValueError("Password must include at least one number.")
    return value


class RegisterRequest(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=200)
    email: str = Field(..., min_length=5, max_length=320)
    password: str = Field(..., min_length=8, max_length=128)
    workspace_name: str | None = Field(default=None, max_length=200)

    @field_validator("full_name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Full name must be at least 2 characters.")
        return cleaned

    @field_validator("email")
    @classmethod
    def check_email(cls, value: str) -> str:
        return _normalize_email(value)

    @field_validator("password")
    @classmethod
    def check_password(cls, value: str) -> str:
        return _validate_strong_password(value)


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=320)
    password: str = Field(..., min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def check_email(cls, value: str) -> str:
        return _normalize_email(value)


class RefreshTokenRequest(BaseModel):
    refresh_token: str = Field(..., min_length=10)


class LogoutRequest(BaseModel):
    refresh_token: str | None = Field(default=None)


class ProfileUpdateRequest(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=200)
    default_workspace_id: str | None = Field(default=None, max_length=64)

    @field_validator("full_name")
    @classmethod
    def clean_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Full name must be at least 2 characters.")
        return cleaned


class PasswordChangeRequest(BaseModel):
    current_password: str = Field(..., min_length=1, max_length=128)
    new_password: str = Field(..., min_length=8, max_length=128)

    @field_validator("new_password")
    @classmethod
    def check_new_password(cls, value: str) -> str:
        return _validate_strong_password(value)


class WorkspaceMembershipSummary(BaseModel):
    workspace_id: str
    workspace_name: str
    role: str
    is_default: bool = False


class UserResponse(BaseModel):
    id: str
    email: str
    full_name: str
    is_active: bool
    is_verified: bool
    default_workspace_id: str | None
    workspace_id: str
    role: str
    workspaces: list[WorkspaceMembershipSummary] = Field(default_factory=list)
    last_login_at: datetime | None = None
    created_at: datetime


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserResponse


class MessageResponse(BaseModel):
    status: str = "ok"
    message: str


class WorkspaceMemberResponse(BaseModel):
    user_id: str
    email: str
    full_name: str
    role: str
    created_at: datetime


class AuditLogResponse(BaseModel):
    id: str
    workspace_id: str | None
    user_id: str | None
    action: str
    resource_type: str | None
    resource_id: str | None
    status: str
    detail_json: dict
    created_at: datetime
