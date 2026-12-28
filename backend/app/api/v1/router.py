from fastapi import APIRouter

from app.api.v1.endpoints import (
    auth,
    distributed,
    evaluations,
    events,
    health,
    ingestion,
    knowledge_graph,
    models,
    multimodal,
    processing,
    rag,
    search,
)

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(models.router)
api_router.include_router(ingestion.router)
api_router.include_router(processing.router)
api_router.include_router(distributed.router)
api_router.include_router(knowledge_graph.router)
api_router.include_router(search.router)
api_router.include_router(rag.router)
api_router.include_router(multimodal.router)
api_router.include_router(events.router)
api_router.include_router(evaluations.router)
