from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock

from fastapi.testclient import TestClient
import pytest
from starlette.websockets import WebSocketDisconnect

from app.api.v1.endpoints.auth import get_auth_service
from app.core.config import get_settings
from app.core.dependencies import (
    AuthenticatedUser,
    _auth_rate_limiter,
    get_current_user,
    resolve_jwt_secret,
)
from app.core.exceptions import AppException
from app.core.security import (
    SlidingWindowRateLimiter,
    WorkspaceRole,
    create_jwt_token,
    hash_password,
)
from app.infrastructure.database.models import (
    RefreshTokenRecord,
    UserRecord,
    WorkspaceMemberRecord,
    WorkspaceRecord,
)
from app.infrastructure.database.session import get_db_session
from app.main import app
from app.services.auth_service import AuthService


class InMemoryAuthRepo:
    """In-memory fake matching AuthRepository interface for deterministic auth unit/API tests."""

    def __init__(self) -> None:
        self.users: dict[str, UserRecord] = {}
        self.workspaces: dict[str, WorkspaceRecord] = {}
        self.memberships: list[WorkspaceMemberRecord] = []
        self.refresh_tokens: dict[str, RefreshTokenRecord] = {}

    async def get_user_by_email(self, email: str) -> UserRecord | None:
        target = email.strip().lower()
        return next((u for u in self.users.values() if u.email == target), None)

    async def get_user_by_id(self, user_id: str) -> UserRecord | None:
        return self.users.get(user_id)

    async def create_user(
        self,
        *,
        user_id: str,
        email: str,
        full_name: str,
        hashed_password: str,
        default_workspace_id: str,
    ) -> UserRecord:
        now = datetime.now(timezone.utc)
        u = UserRecord(
            id=user_id,
            email=email.strip().lower(),
            full_name=full_name.strip(),
            hashed_password=hashed_password,
            is_active=True,
            is_verified=False,
            default_workspace_id=default_workspace_id,
            created_at=now,
            updated_at=now,
        )
        self.users[u.id] = u
        return u

    async def create_workspace(self, *, workspace_id: str, name: str, owner_id: str) -> WorkspaceRecord:
        now = datetime.now(timezone.utc)
        ws = WorkspaceRecord(id=workspace_id, name=name.strip(), owner_id=owner_id, created_at=now, updated_at=now)
        self.workspaces[ws.id] = ws
        return ws

    async def add_workspace_member(self, *, workspace_id: str, user_id: str, role: str) -> WorkspaceMemberRecord:
        now = datetime.now(timezone.utc)
        m = WorkspaceMemberRecord(
            id=f"wsm_{len(self.memberships) + 1}",
            workspace_id=workspace_id,
            user_id=user_id,
            role=role,
            created_at=now,
            updated_at=now,
        )
        self.memberships.append(m)
        return m

    async def get_membership(self, *, workspace_id: str, user_id: str) -> WorkspaceMemberRecord | None:
        return next(
            (m for m in self.memberships if m.workspace_id == workspace_id and m.user_id == user_id),
            None,
        )

    async def list_user_memberships(self, user_id: str):
        return [
            (m, self.workspaces[m.workspace_id])
            for m in self.memberships
            if m.user_id == user_id and m.workspace_id in self.workspaces
        ]

    async def list_workspace_members(self, workspace_id: str):
        return [
            (m, self.users[m.user_id])
            for m in self.memberships
            if m.workspace_id == workspace_id and m.user_id in self.users
        ]

    async def store_refresh_token(self, *, jti: str, user_id: str, workspace_id: str, expires_at: datetime):
        rt = RefreshTokenRecord(
            id=f"rt_{len(self.refresh_tokens) + 1}",
            jti=jti,
            user_id=user_id,
            workspace_id=workspace_id,
            expires_at=expires_at,
            revoked_at=None,
            created_at=datetime.now(timezone.utc),
        )
        self.refresh_tokens[jti] = rt
        return rt

    async def get_refresh_token_by_jti(self, jti: str) -> RefreshTokenRecord | None:
        return self.refresh_tokens.get(jti)

    async def revoke_refresh_token(self, jti: str) -> None:
        rt = self.refresh_tokens.get(jti)
        if rt and rt.revoked_at is None:
            rt.revoked_at = datetime.now(timezone.utc)

    async def revoke_all_user_refresh_tokens(self, user_id: str) -> None:
        now = datetime.now(timezone.utc)
        for rt in self.refresh_tokens.values():
            if rt.user_id == user_id and rt.revoked_at is None:
                rt.revoked_at = now


def _make_fake_session():
    session = AsyncMock()
    session.flush = AsyncMock()
    session.commit = AsyncMock()
    session.refresh = AsyncMock()
    return session


def _build_auth_service(repo: InMemoryAuthRepo) -> AuthService:
    svc = AuthService(session=_make_fake_session(), settings=get_settings())
    svc._repo = repo  # type: ignore[assignment]
    return svc


@pytest.fixture
def auth_env():
    repo = InMemoryAuthRepo()
    svc = _build_auth_service(repo)

    async def override_auth_service():
        return svc

    async def override_db():
        yield _make_fake_session()

    app.dependency_overrides[get_auth_service] = override_auth_service
    app.dependency_overrides[get_db_session] = override_db
    try:
        yield repo, svc
    finally:
        app.dependency_overrides.pop(get_auth_service, None)
        app.dependency_overrides.pop(get_db_session, None)


def _override_user(repo: InMemoryAuthRepo, user_id: str, workspace_id: str, role: WorkspaceRole):
    user = repo.users[user_id]
    async def _dep():
        return AuthenticatedUser(
            user_id=user.id,
            email=user.email,
            full_name=user.full_name,
            workspace_id=workspace_id,
            role=role,
            is_active=user.is_active,
            is_verified=user.is_verified,
        )
    return _dep


def test_register_duplicate_login_refresh_and_logout(auth_env) -> None:
    repo, _svc = auth_env
    with TestClient(app) as client:
        # 1. Register succeeds and provisions default workspace with Owner role
        r = client.post(
            "/api/v1/auth/register",
            json={
                "full_name": "Alice Mercer",
                "email": "alice@example.com",
                "password": "Password123!",
                "workspace_name": "Alice Ops",
            },
        )
        assert r.status_code == 201
        data = r.json()
        assert data["token_type"] == "bearer"
        assert data["access_token"]
        assert data["refresh_token"]
        assert data["user"]["email"] == "alice@example.com"
        assert data["user"]["role"] == "owner"
        user_id = data["user"]["id"]
        ws_id = data["user"]["workspace_id"]
        refresh_1 = data["refresh_token"]

        # 2. Duplicate registration returns 409
        r_dup = client.post(
            "/api/v1/auth/register",
            json={
                "full_name": "Alice Clone",
                "email": "ALICE@example.com",
                "password": "Password123!",
            },
        )
        assert r_dup.status_code == 409
        assert r_dup.json()["code"] == "EMAIL_ALREADY_EXISTS"

        # 3. Login failure returns 401
        r_bad = client.post(
            "/api/v1/auth/login",
            json={"email": "alice@example.com", "password": "WrongPassword1"},
        )
        assert r_bad.status_code == 401
        assert r_bad.json()["code"] == "INVALID_CREDENTIALS"

        # 4. Login success returns tokens
        r_login = client.post(
            "/api/v1/auth/login",
            json={"email": "alice@example.com", "password": "Password123!"},
        )
        assert r_login.status_code == 200
        assert r_login.json()["user"]["id"] == user_id

        # 5. Token refresh rotates refresh token (old becomes revoked)
        r_ref = client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_1})
        assert r_ref.status_code == 200
        refresh_2 = r_ref.json()["refresh_token"]
        assert refresh_2 != refresh_1

        r_reuse = client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_1})
        assert r_reuse.status_code == 401
        assert r_reuse.json()["code"] == "TOKEN_REVOKED"

        # 6. Logout revokes active refresh token
        app.dependency_overrides[get_current_user] = _override_user(repo, user_id, ws_id, WorkspaceRole.OWNER)
        try:
            r_out = client.post("/api/v1/auth/logout", json={"refresh_token": refresh_2})
            assert r_out.status_code == 200
            r_after = client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_2})
            assert r_after.status_code == 401
        finally:
            app.dependency_overrides.pop(get_current_user, None)


def test_disabled_account_cannot_login(auth_env) -> None:
    repo, _svc = auth_env
    with TestClient(app) as client:
        r = client.post(
            "/api/v1/auth/register",
            json={
                "full_name": "Disabled User",
                "email": "disabled@example.com",
                "password": "Password123!",
            },
        )
        assert r.status_code == 201
        repo.users[r.json()["user"]["id"]].is_active = False

        r_login = client.post(
            "/api/v1/auth/login",
            json={"email": "disabled@example.com", "password": "Password123!"},
        )
        assert r_login.status_code == 403
        assert r_login.json()["code"] == "ACCOUNT_DISABLED"


@pytest.mark.parametrize(
    "method,path",
    [
        ("GET", "/api/v1/auth/me"),
        ("GET", "/api/v1/ingestion/documents"),
        ("GET", "/api/v1/processing/documents/doc_1/status"),
        ("GET", "/api/v1/distributed/jobs"),
        ("GET", "/api/v1/knowledge-graph/analytics/overview"),
        ("GET", "/api/v1/search/analytics"),
        ("GET", "/api/v1/rag/analytics"),
        ("GET", "/api/v1/multimodal/analytics"),
        ("GET", "/api/v1/events/stats"),
        ("GET", "/api/v1/evaluations/analytics"),
    ],
)
def test_protected_endpoints_reject_unauthenticated_requests(method: str, path: str) -> None:
    with TestClient(app) as client:
        resp = client.request(method, path)
        assert resp.status_code == 401, f"Expected 401 for {method} {path}, got {resp.status_code}"


def test_header_only_identity_rejected_without_jwt() -> None:
    with TestClient(app) as client:
        resp = client.get(
            "/api/v1/ingestion/documents",
            headers={"X-Owner-Id": "spoofed_owner", "X-Workspace-Id": "spoofed_ws"},
        )
        assert resp.status_code == 401


def test_expired_token_rejected() -> None:
    settings = get_settings()
    expired = create_jwt_token(
        subject="usr_1",
        workspace_id="ws_1",
        role=WorkspaceRole.OWNER,
        secret_key=resolve_jwt_secret(settings),
        expires_delta=timedelta(seconds=-30),
        issuer=settings.jwt_issuer,
        audience=settings.jwt_audience,
        algorithm=settings.jwt_algorithm,
    )
    with TestClient(app) as client:
        resp = client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {expired}"},
        )
        assert resp.status_code == 401
        assert resp.json()["code"] == "INVALID_TOKEN"


def test_unauthorized_workspace_membership_denied() -> None:
    settings = get_settings()
    valid_token = create_jwt_token(
        subject="usr_member",
        workspace_id="ws_alpha",
        role=WorkspaceRole.ANALYST,
        secret_key=resolve_jwt_secret(settings),
        issuer=settings.jwt_issuer,
        audience=settings.jwt_audience,
        algorithm=settings.jwt_algorithm,
    )
    fake_user = UserRecord(
        id="usr_member",
        email="member@example.com",
        full_name="Member User",
        hashed_password=hash_password("Password123!"),
        is_active=True,
        is_verified=False,
        default_workspace_id="ws_alpha",
    )

    user_result = MagicMock()
    user_result.scalar_one_or_none.return_value = fake_user
    member_result = MagicMock()
    member_result.scalar_one_or_none.return_value = None  # Not a member of ws_beta

    fake_session = AsyncMock()
    fake_session.execute = AsyncMock(side_effect=[user_result, member_result])

    async def override_db():
        yield fake_session

    app.dependency_overrides[get_db_session] = override_db
    try:
        with TestClient(app) as client:
            resp = client.get(
                "/api/v1/auth/me",
                headers={
                    "Authorization": f"Bearer {valid_token}",
                    "X-Workspace-Id": "ws_beta",
                },
            )
            assert resp.status_code == 403
            assert resp.json()["code"] == "WORKSPACE_ACCESS_DENIED"
    finally:
        app.dependency_overrides.pop(get_db_session, None)


def test_websocket_rejects_unauthenticated_connection() -> None:
    with TestClient(app) as client:
        with pytest.raises(WebSocketDisconnect) as exc_info:
            with client.websocket_connect("/api/v1/events/ws?owner_id=spoof&workspace_id=spoof"):
                pass
        assert exc_info.value.code == 1008


def test_auth_me_returns_authenticated_user(auth_env) -> None:
    repo, _svc = auth_env
    with TestClient(app) as client:
        r_reg = client.post(
            "/api/v1/auth/register",
            json={
                "full_name": "Bob Analyst",
                "email": "bob@example.com",
                "password": "Password123!",
            },
        )
        assert r_reg.status_code == 201
        user_id = r_reg.json()["user"]["id"]
        ws_id = r_reg.json()["user"]["workspace_id"]

        app.dependency_overrides[get_current_user] = _override_user(repo, user_id, ws_id, WorkspaceRole.OWNER)
        try:
            r_me = client.get("/api/v1/auth/me")
            assert r_me.status_code == 200
            assert r_me.json()["email"] == "bob@example.com"
            assert r_me.json()["workspace_id"] == ws_id

            r_members = client.get("/api/v1/auth/workspace/members")
            assert r_members.status_code == 200
            assert len(r_members.json()) == 1
            assert r_members.json()[0]["role"] == "owner"
        finally:
            app.dependency_overrides.pop(get_current_user, None)
