from redis.asyncio import Redis

from app.infrastructure.database.interfaces import CacheStore


class RedisCacheStore(CacheStore):
    """Async Redis 7 adapter for caching and lightweight job coordination."""

    def __init__(self, url: str, *, key_prefix: str = "rk_grid") -> None:
        self._url = url
        self._key_prefix = key_prefix.strip(":")
        self._client: Redis | None = None

    def _get_client(self) -> Redis:
        if self._client is None:
            self._client = Redis.from_url(
                self._url,
                decode_responses=True,
                socket_connect_timeout=2,
                socket_timeout=2,
            )
        return self._client

    def _namespaced(self, key: str) -> str:
        return f"{self._key_prefix}:{key}"

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    async def get(self, key: str) -> str | None:
        return await self._get_client().get(self._namespaced(key))

    async def set(self, key: str, value: str, *, ttl_seconds: int | None = None) -> None:
        await self._get_client().set(self._namespaced(key), value, ex=ttl_seconds)

    async def delete(self, key: str) -> int:
        return int(await self._get_client().delete(self._namespaced(key)))

    async def set_job_status(
        self,
        *,
        workspace_id: str,
        job_id: str,
        status: str,
        ttl_seconds: int = 3600,
    ) -> None:
        key = f"jobs:{workspace_id}:{job_id}"
        await self.set(key, status, ttl_seconds=ttl_seconds)

    async def get_job_status(self, *, workspace_id: str, job_id: str) -> str | None:
        return await self.get(f"jobs:{workspace_id}:{job_id}")

    async def ping(self) -> bool:
        try:
            return bool(await self._get_client().ping())
        except Exception:
            return False
