from datetime import datetime, timezone
import time

from app.core.config import Settings
from app.infrastructure.database.neo4j_store import Neo4jGraphStore
from app.infrastructure.database.qdrant_store import QdrantVectorStore
from app.infrastructure.database.redis_store import RedisCacheStore
from app.infrastructure.database.session import PostgresDatabaseAdapter
from app.infrastructure.storage.local_storage import LocalFileStorage
from app.schemas.health import ComponentStatus, HealthResponse, StorageHealthResponse

_START_TIME = time.monotonic()


class HealthService:
    """Reports lightweight API health and on-demand storage readiness separately."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def get_health(self) -> HealthResponse:
        uptime = round(max(0.0, time.monotonic() - _START_TIME), 3)

        components = [
            ComponentStatus(
                name="api",
                status="ready",
                configured=True,
                detail="FastAPI router active",
            ),
            ComponentStatus(
                name="postgresql",
                status="configured" if self._settings.postgres_configured else "standby",
                configured=self._settings.postgres_configured,
                detail="Use /api/v1/health/storage for live connectivity",
            ),
            ComponentStatus(
                name="neo4j",
                status="configured" if self._settings.neo4j_configured else "standby",
                configured=self._settings.neo4j_configured,
                detail="Use /api/v1/health/storage for live connectivity",
            ),
            ComponentStatus(
                name="redis",
                status="configured" if self._settings.redis_configured else "standby",
                configured=self._settings.redis_configured,
                detail="Use /api/v1/health/storage for live connectivity",
            ),
            ComponentStatus(
                name="qdrant",
                status="configured" if self._settings.qdrant_configured else "standby",
                configured=self._settings.qdrant_configured,
                detail="Use /api/v1/health/storage for live connectivity",
            ),
            ComponentStatus(
                name="ai_engine",
                status="disabled" if self._settings.ai_provider == "none" else "configured",
                configured=self._settings.ai_provider != "none",
                detail="Provider interfaces ready; no models loaded in Phase 3",
            ),
        ]

        return HealthResponse(
            status="ok",
            service=self._settings.app_name,
            version=self._settings.app_version,
            environment=self._settings.app_env,
            timestamp=datetime.now(timezone.utc),
            uptime_seconds=uptime,
            components=components,
        )

    async def get_storage_health(self) -> StorageHealthResponse:
        services: list[ComponentStatus] = []

        # Local D: drive storage
        local_store = LocalFileStorage(self._settings.local_storage_dir)
        local_ok = local_store.is_ready()
        services.append(
            ComponentStatus(
                name="local_storage",
                status="ready" if local_ok else "unavailable",
                configured=True,
                detail=str(local_store.root),
            )
        )

        # PostgreSQL + pgvector
        if self._settings.postgres_configured:
            pg = PostgresDatabaseAdapter(self._settings.resolved_database_url)
            try:
                pg_ok = await pg.ping()
                vec_ok = await pg.has_pgvector() if pg_ok else False
                detail = (
                    "Connected (pgvector enabled)"
                    if pg_ok and vec_ok
                    else "Connected (pgvector missing)"
                    if pg_ok
                    else "Configured but unreachable"
                )
                services.append(
                    ComponentStatus(
                        name="postgresql",
                        status="ready" if pg_ok else "unavailable",
                        configured=True,
                        detail=detail,
                    )
                )
            finally:
                await pg.disconnect()
        else:
            services.append(
                ComponentStatus(
                    name="postgresql",
                    status="unconfigured",
                    configured=False,
                    detail="Set DATABASE_URL or POSTGRES_USER/PASSWORD in backend/.env",
                )
            )

        # Neo4j
        if self._settings.neo4j_configured:
            neo4j = Neo4jGraphStore(
                uri=self._settings.neo4j_uri,
                user=self._settings.neo4j_user,
                password=self._settings.neo4j_password,
            )
            try:
                neo_ok = await neo4j.ping()
                services.append(
                    ComponentStatus(
                        name="neo4j",
                        status="ready" if neo_ok else "unavailable",
                        configured=True,
                        detail="Connected" if neo_ok else "Configured but unreachable",
                    )
                )
            finally:
                await neo4j.close()
        else:
            services.append(
                ComponentStatus(
                    name="neo4j",
                    status="unconfigured",
                    configured=False,
                    detail="Set NEO4J_USER/NEO4J_PASSWORD in backend/.env",
                )
            )

        # Redis
        if self._settings.redis_configured:
            redis = RedisCacheStore(self._settings.redis_url)
            try:
                redis_ok = await redis.ping()
                services.append(
                    ComponentStatus(
                        name="redis",
                        status="ready" if redis_ok else "unavailable",
                        configured=True,
                        detail="Connected" if redis_ok else "Configured but unreachable",
                    )
                )
            finally:
                await redis.close()
        else:
            services.append(
                ComponentStatus(
                    name="redis",
                    status="unconfigured",
                    configured=False,
                    detail="Set REDIS_URL in backend/.env",
                )
            )

        # Qdrant
        if self._settings.qdrant_configured:
            qdrant = QdrantVectorStore(
                url=self._settings.qdrant_url,
                api_key=self._settings.qdrant_api_key,
                default_collection=self._settings.qdrant_default_collection,
            )
            try:
                qdrant_ok = await qdrant.ping()
                services.append(
                    ComponentStatus(
                        name="qdrant",
                        status="ready" if qdrant_ok else "unavailable",
                        configured=True,
                        detail="Connected" if qdrant_ok else "Configured but unreachable",
                    )
                )
            finally:
                await qdrant.close()
        else:
            services.append(
                ComponentStatus(
                    name="qdrant",
                    status="unconfigured",
                    configured=False,
                    detail="Set QDRANT_URL in backend/.env",
                )
            )

        overall = "ready" if all(s.status == "ready" for s in services) else "degraded"
        return StorageHealthResponse(
            status=overall,
            timestamp=datetime.now(timezone.utc),
            services=services,
        )
