from typing import Any, Sequence

from qdrant_client import AsyncQdrantClient
from qdrant_client.models import (
    Distance,
    FieldCondition,
    Filter,
    FilterSelector,
    MatchAny,
    MatchValue,
    PointStruct,
    VectorParams,
)

from app.infrastructure.database.interfaces import VectorStore


class QdrantVectorStore(VectorStore):
    """Async Qdrant adapter with strict owner/workspace payload isolation."""

    def __init__(
        self,
        url: str,
        *,
        api_key: str | None = None,
        default_collection: str = "rk_grid_documents",
        timeout_seconds: float = 5.0,
    ) -> None:
        self._url = url
        self._api_key = api_key or None
        self._default_collection = default_collection
        self._timeout_seconds = timeout_seconds
        self._client: AsyncQdrantClient | None = None

    @property
    def default_collection(self) -> str:
        return self._default_collection

    def _get_client(self) -> AsyncQdrantClient:
        if self._client is None:
            self._client = AsyncQdrantClient(
                url=self._url,
                api_key=self._api_key,
                timeout=self._timeout_seconds,
            )
        return self._client

    async def close(self) -> None:
        if self._client is not None:
            await self._client.close()
            self._client = None

    async def ensure_collection(
        self,
        *,
        vector_size: int,
        collection_name: str | None = None,
        distance: Distance = Distance.COSINE,
    ) -> str:
        name = collection_name or self._default_collection
        client = self._get_client()
        exists = await client.collection_exists(name)
        if not exists:
            await client.create_collection(
                collection_name=name,
                vectors_config=VectorParams(size=vector_size, distance=distance),
            )
        else:
            info = await client.get_collection(name)
            existing_size = self._extract_vector_size(info)
            if existing_size is not None and existing_size != vector_size:
                raise ValueError(
                    f"Collection '{name}' vector dimension mismatch: "
                    f"existing={existing_size}, requested={vector_size}."
                )
        return name

    @staticmethod
    def _extract_vector_size(collection_info: Any) -> int | None:
        try:
            vectors = collection_info.config.params.vectors
            if hasattr(vectors, "size"):
                return int(vectors.size)
            if isinstance(vectors, dict) and vectors:
                first = next(iter(vectors.values()))
                return int(first.size) if hasattr(first, "size") else None
        except Exception:
            return None
        return None

    async def upsert_vectors(
        self,
        *,
        points: Sequence[PointStruct],
        collection_name: str | None = None,
    ) -> None:
        if not points:
            return
        name = collection_name or self._default_collection
        await self._get_client().upsert(collection_name=name, points=list(points))

    async def delete_by_document(
        self,
        *,
        document_id: str,
        workspace_id: str,
        owner_id: str,
        collection_name: str | None = None,
    ) -> None:
        name = collection_name or self._default_collection
        client = self._get_client()
        if not await client.collection_exists(name):
            return
        doc_filter = Filter(
            must=[
                FieldCondition(key="workspace_id", match=MatchValue(value=workspace_id)),
                FieldCondition(key="owner_id", match=MatchValue(value=owner_id)),
                FieldCondition(key="document_id", match=MatchValue(value=document_id)),
            ]
        )
        await client.delete(
            collection_name=name,
            points_selector=FilterSelector(filter=doc_filter),
        )

    async def search_scoped(
        self,
        *,
        vector: Sequence[float],
        workspace_id: str,
        owner_id: str,
        limit: int = 10,
        score_threshold: float | None = None,
        metadata_filters: dict[str, Any] | None = None,
        collection_name: str | None = None,
    ) -> list[dict[str, Any]]:
        name = collection_name or self._default_collection
        client = self._get_client()
        if not await client.collection_exists(name):
            return []

        must_conditions: list[FieldCondition] = [
            FieldCondition(key="workspace_id", match=MatchValue(value=workspace_id)),
            FieldCondition(key="owner_id", match=MatchValue(value=owner_id)),
        ]
        filters = metadata_filters or {}
        if filters.get("document_ids"):
            must_conditions.append(
                FieldCondition(key="document_id", match=MatchAny(any=list(filters["document_ids"])))
            )
        if filters.get("file_format"):
            must_conditions.append(
                FieldCondition(key="file_format", match=MatchValue(value=str(filters["file_format"]).lower()))
            )
        if filters.get("chunk_type"):
            must_conditions.append(
                FieldCondition(key="chunk_type", match=MatchValue(value=str(filters["chunk_type"])))
            )
        if filters.get("source_type"):
            must_conditions.append(
                FieldCondition(key="source_type", match=MatchValue(value=str(filters["source_type"])))
            )
        if filters.get("page_number") is not None:
            must_conditions.append(
                FieldCondition(key="page_number", match=MatchValue(value=int(filters["page_number"])))
            )
        if filters.get("sheet_name"):
            must_conditions.append(
                FieldCondition(key="sheet_name", match=MatchValue(value=str(filters["sheet_name"])))
            )
        if filters.get("embedding_model"):
            must_conditions.append(
                FieldCondition(key="embedding_model", match=MatchValue(value=str(filters["embedding_model"])))
            )

        query_filter = Filter(must=must_conditions)
        results = await client.query_points(
            collection_name=name,
            query=list(vector),
            query_filter=query_filter,
            limit=max(1, min(int(limit), 100)),
            score_threshold=score_threshold,
        )
        return [
            {
                "id": str(point.id),
                "score": float(point.score),
                "payload": dict(point.payload or {}),
            }
            for point in results.points
        ]

    async def list_collections(self) -> list[dict[str, Any]]:
        client = self._get_client()
        resp = await client.get_collections()
        out: list[dict[str, Any]] = []
        for col in resp.collections:
            info = await client.get_collection(col.name)
            out.append(
                {
                    "name": col.name,
                    "points_count": int(getattr(info, "points_count", 0) or 0),
                    "vector_size": self._extract_vector_size(info),
                    "status": str(getattr(info, "status", "unknown")),
                }
            )
        return out

    async def get_collection_stats(self, collection_name: str | None = None) -> dict[str, Any]:
        name = collection_name or self._default_collection
        client = self._get_client()
        if not await client.collection_exists(name):
            return {"name": name, "exists": False, "points_count": 0, "vector_size": None}
        info = await client.get_collection(name)
        return {
            "name": name,
            "exists": True,
            "points_count": int(getattr(info, "points_count", 0) or 0),
            "vector_size": self._extract_vector_size(info),
            "status": str(getattr(info, "status", "unknown")),
        }

    async def ping(self) -> bool:
        try:
            await self._get_client().get_collections()
            return True
        except Exception:
            return False
