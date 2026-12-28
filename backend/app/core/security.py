from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from enum import Enum
import secrets
import time
from uuid import uuid4

import bcrypt
from jose import JWTError, jwt


class WorkspaceRole(str, Enum):
    OWNER = "owner"
    ADMIN = "admin"
    EDITOR = "editor"
    ANALYST = "analyst"
    VIEWER = "viewer"


ROLE_PERMISSIONS: dict[WorkspaceRole, frozenset[str]] = {
    WorkspaceRole.OWNER: frozenset({"read", "write", "delete", "manage_members", "manage_settings", "admin"}),
    WorkspaceRole.ADMIN: frozenset({"read", "write", "delete", "manage_members", "manage_settings"}),
    WorkspaceRole.EDITOR: frozenset({"read", "write"}),
    WorkspaceRole.ANALYST: frozenset({"read", "write"}),
    WorkspaceRole.VIEWER: frozenset({"read"}),
}


def has_permission(role: WorkspaceRole | str, permission: str) -> bool:
    try:
        r = role if isinstance(role, WorkspaceRole) else WorkspaceRole(str(role).lower())
    except ValueError:
        return False
    return permission in ROLE_PERMISSIONS[r]


def hash_password(password: str) -> str:
    if not password or len(password) < 8:
        raise ValueError("Password must be at least 8 characters long.")
    hashed = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt())
    return hashed.decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    if not plain_password or not hashed_password:
        return False
    try:
        return bcrypt.checkpw(plain_password.encode("utf-8"), hashed_password.encode("utf-8"))
    except Exception:
        return False


def validate_production_secret(secret: str, *, app_env: str) -> str:
    cleaned = (secret or "").strip()
    if app_env.lower() == "production":
        if len(cleaned) < 32 or cleaned.lower() in {"changeme", "secret", "development"}:
            raise RuntimeError(
                "Production JWT_SECRET_KEY must be set and at least 32 characters long."
            )
        return cleaned
    return cleaned or f"dev-ephemeral-{secrets.token_urlsafe(24)}"


def create_jwt_token(
    *,
    subject: str,
    workspace_id: str,
    role: WorkspaceRole | str,
    secret_key: str,
    token_type: str = "access",
    expires_delta: timedelta | None = None,
    issuer: str = "rk-cognitive-grid",
    audience: str = "rk-cognitive-grid-api",
    algorithm: str = "HS256",
) -> str:
    now = datetime.now(timezone.utc)
    ttl = expires_delta or (timedelta(minutes=30) if token_type == "access" else timedelta(days=7))
    payload = {
        "sub": subject,
        "ws": workspace_id,
        "role": role.value if isinstance(role, WorkspaceRole) else str(role),
        "typ": token_type,
        "jti": uuid4().hex,
        "iss": issuer,
        "aud": audience,
        "iat": int(now.timestamp()),
        "exp": int((now + ttl).timestamp()),
    }
    return jwt.encode(payload, secret_key, algorithm=algorithm)


def decode_jwt_token(
    token: str,
    *,
    secret_key: str,
    expected_type: str = "access",
    issuer: str = "rk-cognitive-grid",
    audience: str = "rk-cognitive-grid-api",
    algorithm: str = "HS256",
) -> dict:
    try:
        claims = jwt.decode(
            token,
            secret_key,
            algorithms=[algorithm],
            issuer=issuer,
            audience=audience,
        )
    except JWTError as exc:
        raise ValueError(f"Invalid or expired token: {type(exc).__name__}") from exc
    if claims.get("typ") != expected_type:
        raise ValueError(f"Unexpected token type '{claims.get('typ')}'; expected '{expected_type}'.")
    return claims


class SlidingWindowRateLimiter:
    """Thread-safe-enough in-process sliding-window rate limiter for single-node/dev."""

    def __init__(self, *, max_requests: int = 120, window_seconds: int = 60) -> None:
        self._max_requests = max(1, int(max_requests))
        self._window_seconds = max(1, int(window_seconds))
        self._buckets: dict[str, deque[float]] = defaultdict(deque)

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        cutoff = now - self._window_seconds
        dq = self._buckets[key]
        while dq and dq[0] < cutoff:
            dq.popleft()
        if len(dq) >= self._max_requests:
            return False
        dq.append(now)
        return True
