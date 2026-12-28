from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.dependencies import AuthenticatedUser, get_current_user
from app.core.security import WorkspaceRole
from app.infrastructure.database.models import AuditLogRecord
from app.infrastructure.database.session import get_db_session
from app.main import app
from app.services.audit_service import AuditService, _sanitize_details
from app.services.model_management_service import ModelManagementService


def test_audit_secret_redaction() -> None:
    cleaned = _sanitize_details(
        {
            "email": "alice@example.com",
            "password": "SuperSecretPassword!",
            "access_token": "jwt.token.value",
            "refresh_token": "rt.value",
            "api_key": "sk-1234",
            "role": "owner",
        }
    )
    assert cleaned["email"] == "alice@example.com"
    assert cleaned["role"] == "owner"
    assert cleaned["password"] == "[REDACTED]"
    assert cleaned["access_token"] == "[REDACTED]"
    assert cleaned["refresh_token"] == "[REDACTED]"
    assert cleaned["api_key"] == "[REDACTED]"


async def test_audit_service_records_sanitized_entry() -> None:
    session = AsyncMock()
    session.add = MagicMock()
    session.flush = AsyncMock()
    svc = AuditService(session)

    rec = await svc.record(
        action="auth.login",
        workspace_id="ws_1",
        user_id="usr_1",
        resource_type="auth",
        details={"role": "owner", "password": "secret"},
    )
    assert rec.action == "auth.login"
    assert rec.detail_json["password"] == "[REDACTED]"
    session.add.assert_called_once()
    session.flush.assert_awaited_once()


def test_models_endpoint_requires_auth() -> None:
    with TestClient(app) as client:
        assert client.get("/api/v1/models/status").status_code == 401
        assert client.get("/api/v1/models/ollama").status_code == 401


def test_models_status_with_auth_and_offline_ollama() -> None:
    async def override_user():
        return AuthenticatedUser(
            user_id="usr_1",
            email="owner@example.com",
            full_name="Owner User",
            workspace_id="ws_1",
            role=WorkspaceRole.OWNER,
            is_active=True,
            is_verified=True,
        )

    app.dependency_overrides[get_current_user] = override_user
    try:
        with TestClient(app) as client:
            resp = client.get("/api/v1/models/status")
            assert resp.status_code == 200
            data = resp.json()
            assert data["hardware_profile"] == "cpu-lightweight"
            assert "recommended_local_models" in data
            assert data["recommended_local_models"]["llm"]["name"] == "qwen2.5:1.5b"
            assert data["recommended_local_models"]["vision"]["name"] == "moondream:latest"
            assert "active_bindings" in data
            assert data["active_bindings"]["ocr"]["available"] is True
            assert data["active_bindings"]["transcription"]["available"] is True
    finally:
        app.dependency_overrides.pop(get_current_user, None)


def test_audit_logs_rbac_blocks_viewer_and_allows_owner() -> None:
    async def viewer_dep():
        return AuthenticatedUser(
            user_id="usr_v",
            email="viewer@example.com",
            full_name="Viewer",
            workspace_id="ws_1",
            role=WorkspaceRole.VIEWER,
            is_active=True,
            is_verified=True,
        )

    app.dependency_overrides[get_current_user] = viewer_dep
    try:
        with TestClient(app) as client:
            resp = client.get("/api/v1/auth/audit-logs")
            assert resp.status_code == 403
    finally:
        app.dependency_overrides.pop(get_current_user, None)

    async def owner_dep():
        return AuthenticatedUser(
            user_id="usr_o",
            email="owner@example.com",
            full_name="Owner",
            workspace_id="ws_1",
            role=WorkspaceRole.OWNER,
            is_active=True,
            is_verified=True,
        )

    sample = AuditLogRecord(
        id="aud_1",
        workspace_id="ws_1",
        user_id="usr_o",
        action="auth.login",
        resource_type="auth",
        resource_id="usr_o",
        status="success",
        detail_json={"role": "owner"},
        created_at=datetime.now(timezone.utc),
    )
    scalars_mock = MagicMock()
    scalars_mock.all.return_value = [sample]
    exec_result = MagicMock()
    exec_result.scalars.return_value = scalars_mock
    fake_session = AsyncMock()
    fake_session.execute = AsyncMock(return_value=exec_result)

    async def override_db():
        yield fake_session

    app.dependency_overrides[get_current_user] = owner_dep
    app.dependency_overrides[get_db_session] = override_db
    try:
        with TestClient(app) as client:
            resp = client.get("/api/v1/auth/audit-logs")
            assert resp.status_code == 200
            rows = resp.json()
            assert len(rows) == 1
            assert rows[0]["action"] == "auth.login"
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        app.dependency_overrides.pop(get_db_session, None)


async def test_model_management_service_reports_cache_path() -> None:
    svc = ModelManagementService(Settings(ollama_base_url="http://127.0.0.1:19999"))
    status = await svc.get_status()
    assert status["ollama"]["reachable"] is False
    assert "storage" in status["models_cache_path"].lower()
