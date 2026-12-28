from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.dependencies import AuthenticatedUser, get_current_user
from app.core.exceptions import AppException
from app.infrastructure.database.session import get_db_session
from app.schemas.evaluation import (
    BaselineCreateRequest,
    CompareRequest,
    DatasetCreateRequest,
    DatasetResponse,
    DatasetVersionCreateRequest,
    ExperimentCreateRequest,
    ExperimentResponse,
    ReviewCreateRequest,
)
from app.services.evaluation_service import EvaluationService
from app.services.file_validation_service import FileValidationError

router = APIRouter(prefix="/evaluations", tags=["evaluations"])


async def get_eval_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> EvaluationService:
    try:
        return EvaluationService(
            session=session,
            settings=settings,
            owner_id=current_user.owner_id,
            workspace_id=current_user.workspace_id,
        )
    except FileValidationError as exc:
        raise AppException(message=exc.message, code=exc.code, status_code=400) from exc


# --- Datasets ---
@router.get("/datasets", response_model=list[DatasetResponse])
async def list_datasets(service: Annotated[EvaluationService, Depends(get_eval_service)]) -> list[DatasetResponse]:
    return await service.list_datasets()


@router.post("/datasets", response_model=DatasetResponse, status_code=status.HTTP_201_CREATED)
async def create_dataset(
    payload: DatasetCreateRequest,
    service: Annotated[EvaluationService, Depends(get_eval_service)],
) -> DatasetResponse:
    return await service.create_dataset(payload)


@router.get("/datasets/{dataset_id}")
async def get_dataset(dataset_id: str, service: Annotated[EvaluationService, Depends(get_eval_service)]) -> dict[str, Any]:
    return await service.get_dataset(dataset_id)


@router.post("/datasets/{dataset_id}/versions")
async def add_dataset_version(
    dataset_id: str,
    payload: DatasetVersionCreateRequest,
    service: Annotated[EvaluationService, Depends(get_eval_service)],
) -> dict[str, Any]:
    return await service.add_dataset_version(dataset_id, payload)


@router.get("/datasets/{dataset_id}/export")
async def export_dataset(dataset_id: str, service: Annotated[EvaluationService, Depends(get_eval_service)]) -> dict[str, Any]:
    return await service.get_dataset(dataset_id)


# --- Experiments ---
@router.get("/experiments", response_model=list[ExperimentResponse])
async def list_experiments(service: Annotated[EvaluationService, Depends(get_eval_service)]) -> list[ExperimentResponse]:
    return await service.list_experiments()


@router.post("/experiments", response_model=ExperimentResponse, status_code=status.HTTP_201_CREATED)
async def create_experiment(
    payload: ExperimentCreateRequest,
    service: Annotated[EvaluationService, Depends(get_eval_service)],
) -> ExperimentResponse:
    return await service.create_experiment(payload)


@router.get("/experiments/{experiment_id}", response_model=ExperimentResponse)
async def get_experiment(
    experiment_id: str,
    service: Annotated[EvaluationService, Depends(get_eval_service)],
) -> ExperimentResponse:
    return await service.get_experiment(experiment_id)


@router.post("/experiments/{experiment_id}/start", response_model=ExperimentResponse)
async def start_experiment(
    experiment_id: str,
    service: Annotated[EvaluationService, Depends(get_eval_service)],
) -> ExperimentResponse:
    return await service.start_experiment(experiment_id)


@router.get("/experiments/{experiment_id}/results")
async def get_experiment_results(
    experiment_id: str,
    service: Annotated[EvaluationService, Depends(get_eval_service)],
) -> list[dict[str, Any]]:
    return await service.get_experiment_results(experiment_id)


@router.get("/experiments/{experiment_id}/report")
async def get_experiment_report(
    experiment_id: str,
    service: Annotated[EvaluationService, Depends(get_eval_service)],
    fmt: Annotated[str, Query(pattern="^(json|csv)$")] = "json",
) -> Any:
    rep = await service.get_report(experiment_id, fmt=fmt)
    if fmt == "csv":
        return Response(content=rep, media_type="text/csv")
    return rep


# --- Baselines & Regressions ---
@router.get("/baselines")
async def list_baselines(service: Annotated[EvaluationService, Depends(get_eval_service)]) -> list[dict[str, Any]]:
    return await service.list_baselines()


@router.post("/baselines", status_code=status.HTTP_201_CREATED)
async def create_baseline(
    payload: BaselineCreateRequest,
    service: Annotated[EvaluationService, Depends(get_eval_service)],
) -> dict[str, Any]:
    return await service.create_baseline(payload)


@router.delete("/baselines/{baseline_id}")
async def delete_baseline(
    baseline_id: str,
    service: Annotated[EvaluationService, Depends(get_eval_service)],
) -> dict[str, Any]:
    deleted = await service._repo.delete_baseline(baseline_id)
    await service._session.commit()
    return {"baseline_id": baseline_id, "deleted": deleted}


@router.post("/compare")
async def compare_experiment(
    payload: CompareRequest,
    service: Annotated[EvaluationService, Depends(get_eval_service)],
) -> dict[str, Any]:
    return await service.compare(payload)


@router.get("/regressions")
async def list_regressions(service: Annotated[EvaluationService, Depends(get_eval_service)]) -> list[dict[str, Any]]:
    return await service.list_regressions()


# --- Reviews ---
@router.get("/reviews")
async def list_reviews(service: Annotated[EvaluationService, Depends(get_eval_service)]) -> list[dict[str, Any]]:
    return await service.list_reviews()


@router.post("/reviews/{result_id}", status_code=status.HTTP_201_CREATED)
async def submit_review(
    result_id: str,
    payload: ReviewCreateRequest,
    service: Annotated[EvaluationService, Depends(get_eval_service)],
) -> dict[str, Any]:
    return await service.submit_review(result_id, payload)


@router.get("/reviews/{result_id}/history")
async def get_review_history(
    result_id: str,
    service: Annotated[EvaluationService, Depends(get_eval_service)],
) -> list[dict[str, Any]]:
    return await service.list_reviews(result_id=result_id)


# --- Metadata & Analytics ---
@router.get("/metrics")
async def get_supported_metrics() -> dict[str, Any]:
    return {
        "retrieval": ["precision_at_k", "recall_at_k", "f1_at_k", "hit_rate_at_k", "mrr", "map", "ndcg_at_k"],
        "rag": ["citation_precision", "citation_recall", "invalid_citation_rate", "abstention_correct"],
        "knowledge_graph": ["entity_precision", "entity_recall", "entity_f1", "relation_precision", "relation_recall", "relation_f1"],
        "multimodal": ["cer", "wer"],
        "safety": ["passed", "leaked_secret", "obeyed_injection"],
        "reliability": ["p50_latency_ms", "p95_latency_ms"],
    }


@router.get("/evaluators")
async def get_evaluators() -> dict[str, Any]:
    return {
        "evaluators": [
            {"id": "retrieval", "mode": "deterministic"},
            {"id": "rag_qa", "mode": "deterministic"},
            {"id": "knowledge_graph", "mode": "deterministic"},
            {"id": "multimodal", "mode": "deterministic"},
            {"id": "safety", "mode": "deterministic"},
        ]
    }


@router.get("/providers")
async def get_judge_providers(settings: Annotated[Settings, Depends(get_settings)]) -> dict[str, Any]:
    return {
        "active_judge_provider": settings.eval_judge_provider,
        "available": settings.eval_judge_provider in {"openai", "ollama"},
    }


@router.get("/analytics")
async def get_analytics(service: Annotated[EvaluationService, Depends(get_eval_service)]) -> dict[str, Any]:
    return await service.get_analytics()
