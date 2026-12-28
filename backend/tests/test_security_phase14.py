from datetime import timedelta

from fastapi.testclient import TestClient
import pytest

from app.core.security import (
    SlidingWindowRateLimiter,
    WorkspaceRole,
    create_jwt_token,
    decode_jwt_token,
    has_permission,
    hash_password,
    validate_production_secret,
    verify_password,
)
from app.main import app


def test_password_hashing_and_verification() -> None:
    hashed = hash_password("StrongPass!2026")
    assert hashed != "StrongPass!2026"
    assert verify_password("StrongPass!2026", hashed) is True
    assert verify_password("WrongPass!2026", hashed) is False
    with pytest.raises(ValueError):
        hash_password("short")


def test_jwt_create_validate_and_type_separation() -> None:
    secret = "test-secret-key-at-least-32-chars-long-123456"
    access = create_jwt_token(
        subject="user_1",
        workspace_id="ws_1",
        role=WorkspaceRole.ANALYST,
        secret_key=secret,
        token_type="access",
    )
    claims = decode_jwt_token(access, secret_key=secret, expected_type="access")
    assert claims["sub"] == "user_1"
    assert claims["ws"] == "ws_1"
    assert claims["role"] == "analyst"

    with pytest.raises(ValueError):
        decode_jwt_token(access, secret_key=secret, expected_type="refresh")

    expired = create_jwt_token(
        subject="user_1",
        workspace_id="ws_1",
        role=WorkspaceRole.VIEWER,
        secret_key=secret,
        expires_delta=timedelta(seconds=-10),
    )
    with pytest.raises(ValueError):
        decode_jwt_token(expired, secret_key=secret)


def test_rbac_permission_matrix() -> None:
    assert has_permission(WorkspaceRole.OWNER, "admin") is True
    assert has_permission(WorkspaceRole.ADMIN, "manage_settings") is True
    assert has_permission(WorkspaceRole.ADMIN, "admin") is False
    assert has_permission(WorkspaceRole.EDITOR, "write") is True
    assert has_permission(WorkspaceRole.EDITOR, "delete") is False
    assert has_permission(WorkspaceRole.VIEWER, "read") is True
    assert has_permission(WorkspaceRole.VIEWER, "write") is False
    assert has_permission("unknown_role", "read") is False


def test_production_secret_validation() -> None:
    with pytest.raises(RuntimeError):
        validate_production_secret("", app_env="production")
    with pytest.raises(RuntimeError):
        validate_production_secret("changeme", app_env="production")
    strong = "a" * 40
    assert validate_production_secret(strong, app_env="production") == strong
    assert validate_production_secret("", app_env="development").startswith("dev-ephemeral-")


def test_sliding_window_rate_limiter() -> None:
    limiter = SlidingWindowRateLimiter(max_requests=2, window_seconds=60)
    assert limiter.allow("client_1") is True
    assert limiter.allow("client_1") is True
    assert limiter.allow("client_1") is False
    assert limiter.allow("client_2") is True


def test_security_headers_and_health_probes() -> None:
    with TestClient(app) as client:
        r_live = client.get("/api/v1/health/live")
        assert r_live.status_code == 200
        assert r_live.json()["status"] == "alive"
        assert r_live.headers["X-Content-Type-Options"] == "nosniff"
        assert r_live.headers["X-Frame-Options"] == "DENY"
        assert r_live.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
        assert r_live.headers["X-Request-Id"].startswith("req_")

        r_ready = client.get("/api/v1/health/ready")
        assert r_ready.status_code == 200
        assert r_ready.json()["status"] == "ready"
