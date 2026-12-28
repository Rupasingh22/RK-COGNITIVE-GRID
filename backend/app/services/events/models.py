from datetime import datetime, timezone
import hashlib
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field

FORBIDDEN_PAYLOAD_KEYS = frozenset(
    {"password", "api_key", "secret", "token", "authorization", "private_key"}
)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def sanitize_event_payload(payload: dict[str, Any] | None) -> dict[str, Any]:
    """Strip any accidentally included credential-like keys from event payloads."""
    if not payload:
        return {}
    clean: dict[str, Any] = {}
    for k, v in payload.items():
        if str(k).lower() in FORBIDDEN_PAYLOAD_KEYS:
            clean[k] = "[REDACTED]"
        elif isinstance(v, dict):
            clean[k] = sanitize_event_payload(v)
        else:
            clean[k] = v
    return clean


def build_idempotency_key(
    *,
    event_type: str,
    owner_id: str,
    workspace_id: str,
    aggregate_id: str,
    suffix: str = "",
) -> str:
    raw = f"{owner_id}:{workspace_id}:{event_type}:{aggregate_id}:{suffix}"
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]
    return f"idk_{digest}"


class EventEnvelope(BaseModel):
    """Standardized, versioned domain event contract."""

    event_id: str = Field(default_factory=lambda: f"evt_{uuid4().hex}")
    event_type: str = Field(..., min_length=3, max_length=128)
    event_version: str = Field(default="1.0", max_length=16)
    owner_id: str = Field(..., min_length=1, max_length=128)
    workspace_id: str = Field(..., min_length=1, max_length=64)
    aggregate_type: str = Field(..., min_length=1, max_length=64)
    aggregate_id: str = Field(..., min_length=1, max_length=128)
    correlation_id: str | None = None
    causation_id: str | None = None
    idempotency_key: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)
    metadata: dict[str, Any] = Field(default_factory=dict)
    occurred_at: datetime = Field(default_factory=_utc_now)

    def resolved_idempotency_key(self) -> str:
        if self.idempotency_key:
            return self.idempotency_key
        return build_idempotency_key(
            event_type=self.event_type,
            owner_id=self.owner_id,
            workspace_id=self.workspace_id,
            aggregate_id=self.aggregate_id,
            suffix=self.event_id,
        )

    def safe_payload(self) -> dict[str, Any]:
        return sanitize_event_payload(self.payload)
