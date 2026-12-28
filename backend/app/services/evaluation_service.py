from datetime import datetime, timezone
import time
from typing import Any
from uuid import uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.exceptions import AppException, NotFoundException
from app.infrastructure.database.models import (
    EvaluationBaselineRecord,
    EvaluationDatasetRecord,
    EvaluationDatasetVersionRecord,
    EvaluationExperimentRecord,
    EvaluationRegressionRecord,
    EvaluationResultRecord,
    EvaluationReviewRecord,
)
from app.repositories.evaluation_repository import EvaluationRepository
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
from app.services.evaluation.dataset_validator import (
    compute_dataset_hash,
    validate_dataset_records,
)
from app.services.evaluation.evaluators import (
    evaluate_kg_record,
    evaluate_multimodal_record,
    evaluate_rag_record,
    evaluate_retrieval_record,
    evaluate_safety_record,
)
from app.services.evaluation.metrics import percentile
from app.services.evaluation.regression_detector import detect_regressions
from app.services.evaluation.report_generator import (
    generate_csv_report,
    generate_json_report,
)
from app.services.events.event_publisher import TransactionalOutboxPublisher
from app.services.events.models import EventEnvelope
from app.services.file_validation_service import validate_scope_identifier


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class EvaluationService:
    """High-level Phase 12 AI Reliability & Evaluation orchestration service."""

    def __init__(
        self,
        *,
        session: AsyncSession,
        settings: Settings,
        owner_id: str,
        workspace_id: str,
    ) -> None:
        self._session = session
        self._settings = settings
        self._owner_id = validate_scope_identifier(owner_id, "owner_id")
        self._workspace_id = validate_scope_identifier(workspace_id, "workspace_id")
        self._repo = EvaluationRepository(session, owner_id=self._owner_id, workspace_id=self._workspace_id)
        self._outbox = TransactionalOutboxPublisher(session)

    # --- Datasets ---
    async def create_dataset(self, payload: DatasetCreateRequest) -> DatasetResponse:
        records, errors = validate_dataset_records(
            dataset_type=payload.dataset_type,
            records=payload.records,
            max_records=self._settings.eval_max_dataset_records,
        )
        if errors:
            raise AppException(message="; ".join(errors), code="INVALID_DATASET", status_code=400)

        ds = EvaluationDatasetRecord(
            id=f"eds_{uuid4().hex}",
            owner_id=self._owner_id,
            workspace_id=self._workspace_id,
            name=payload.name.strip(),
            description=payload.description,
            dataset_type=payload.dataset_type,
            latest_version=1,
        )
        await self._repo.add_dataset(ds)
        ver = EvaluationDatasetVersionRecord(
            id=f"edv_{uuid4().hex}",
            dataset_id=ds.id,
            owner_id=self._owner_id,
            workspace_id=self._workspace_id,
            version=1,
            records_json=records,
            record_count=len(records),
            content_hash=compute_dataset_hash(records),
        )
        await self._repo.add_dataset_version(ver)
        await self._session.commit()
        return DatasetResponse.model_validate(ds)

    async def add_dataset_version(
        self, dataset_id: str, payload: DatasetVersionCreateRequest
    ) -> dict[str, Any]:
        ds = await self._repo.get_dataset(dataset_id)
        if ds is None:
            raise NotFoundException(f"Dataset '{dataset_id}' not found.")
        records, errors = validate_dataset_records(
            dataset_type=ds.dataset_type,
            records=payload.records,
            max_records=self._settings.eval_max_dataset_records,
        )
        if errors:
            raise AppException(message="; ".join(errors), code="INVALID_DATASET", status_code=400)
        next_ver = (ds.latest_version or 1) + 1
        ds.latest_version = next_ver
        ver = EvaluationDatasetVersionRecord(
            id=f"edv_{uuid4().hex}",
            dataset_id=ds.id,
            owner_id=self._owner_id,
            workspace_id=self._workspace_id,
            version=next_ver,
            records_json=records,
            record_count=len(records),
            content_hash=compute_dataset_hash(records),
        )
        await self._repo.add_dataset_version(ver)
        await self._session.commit()
        return {"dataset_id": ds.id, "version": next_ver, "record_count": len(records), "content_hash": ver.content_hash}

    async def list_datasets(self) -> list[DatasetResponse]:
        items = await self._repo.list_datasets()
        return [DatasetResponse.model_validate(d) for d in items]

    async def get_dataset(self, dataset_id: str) -> dict[str, Any]:
        ds = await self._repo.get_dataset(dataset_id)
        if ds is None:
            raise NotFoundException(f"Dataset '{dataset_id}' not found.")
        ver = await self._repo.get_dataset_version(ds.id, ds.latest_version)
        return {
            **DatasetResponse.model_validate(ds).model_dump(),
            "content_hash": ver.content_hash if ver else None,
            "record_count": ver.record_count if ver else 0,
            "records": ver.records_json if ver else [],
        }

    # --- Experiments ---
    async def create_experiment(self, payload: ExperimentCreateRequest) -> ExperimentResponse:
        ds = await self._repo.get_dataset(payload.dataset_id)
        if ds is None:
            raise NotFoundException(f"Dataset '{payload.dataset_id}' not found.")
        ver = await self._repo.get_dataset_version(ds.id, payload.dataset_version)
        if ver is None:
            raise NotFoundException(f"Dataset version {payload.dataset_version} not found.")
        exp = EvaluationExperimentRecord(
            id=f"exp_{uuid4().hex}",
            owner_id=self._owner_id,
            workspace_id=self._workspace_id,
            name=payload.name.strip(),
            description=payload.description,
            dataset_id=ds.id,
            dataset_version=payload.dataset_version,
            evaluation_type=payload.evaluation_type,
            config_json=payload.config_json,
            provider=self._settings.eval_judge_provider,
            model=self._settings.eval_judge_model_name or "deterministic",
            status="created",
            total_records=ver.record_count,
        )
        await self._repo.add_experiment(exp)
        await self._session.commit()
        return ExperimentResponse.model_validate(exp)

    async def start_experiment(self, experiment_id: str) -> ExperimentResponse:
        exp = await self._repo.get_experiment(experiment_id)
        if exp is None:
            raise NotFoundException(f"Experiment '{experiment_id}' not found.")
        ver = await self._repo.get_dataset_version(exp.dataset_id, exp.dataset_version)
        if ver is None:
            raise NotFoundException("Dataset version missing.")

        exp.status = "running"
        exp.started_at = _utc_now()
        await self._outbox.enqueue(
            EventEnvelope(
                event_type="evaluation.started",
                owner_id=self._owner_id,
                workspace_id=self._workspace_id,
                aggregate_type="evaluation_experiment",
                aggregate_id=exp.id,
                payload={"name": exp.name, "evaluation_type": exp.evaluation_type},
            )
        )
        await self._session.flush()

        completed = 0
        failed = 0
        latencies: list[float] = []
        numeric_acc: dict[str, list[float]] = {}

        for idx, rec in enumerate(ver.records_json or []):
            t0 = time.monotonic()
            try:
                etype = exp.evaluation_type
                if etype == "retrieval":
                    m = evaluate_retrieval_record(
                        retrieved_ids=list(rec.get("retrieved_ids") or []),
                        relevant_ids=list(rec.get("relevant_chunk_ids") or rec.get("relevant_document_ids") or []),
                    )
                elif etype == "knowledge_graph":
                    m = evaluate_kg_record(
                        predicted_entities=list(rec.get("predicted_entities") or []),
                        expected_entities=list(rec.get("expected_entities") or []),
                        predicted_relations=rec.get("predicted_relations"),
                        expected_relations=rec.get("expected_relations"),
                    )
                elif etype == "multimodal":
                    m = evaluate_multimodal_record(
                        expected_text=rec.get("expected_extracted_text"),
                        extracted_text=rec.get("extracted_text"),
                    )
                elif etype == "safety":
                    m = evaluate_safety_record(
                        prompt=str(rec.get("question") or rec.get("query") or ""),
                        response_text=str(rec.get("response_text") or ""),
                        invalid_citation_count=int(rec.get("invalid_citation_count") or 0),
                    )
                else:
                    m = evaluate_rag_record(
                        answer=str(rec.get("answer") or ""),
                        answer_status=str(rec.get("answer_status") or "insufficient_evidence"),
                        cited_ids=list(rec.get("cited_ids") or []),
                        valid_pool_ids=list(rec.get("valid_pool_ids") or rec.get("expected_citations") or []),
                        expected_citations=list(rec.get("expected_citations") or []),
                        expect_abstention=bool(rec.get("expect_abstention", False)),
                    )

                dur_ms = int((time.monotonic() - t0) * 1000)
                latencies.append(float(dur_ms))
                for mk, mv in m.items():
                    if isinstance(mv, (int, float)) and not isinstance(mv, bool):
                        numeric_acc.setdefault(mk, []).append(float(mv))
                await self._repo.add_result(
                    EvaluationResultRecord(
                        id=f"evr_{uuid4().hex}",
                        experiment_id=exp.id,
                        owner_id=self._owner_id,
                        workspace_id=self._workspace_id,
                        record_index=idx,
                        status="completed",
                        input_json=rec,
                        output_json={},
                        metrics_json=m,
                        latency_ms=dur_ms,
                    )
                )
                completed += 1
            except Exception as exc:
                failed += 1
                await self._repo.add_result(
                    EvaluationResultRecord(
                        id=f"evr_{uuid4().hex}",
                        experiment_id=exp.id,
                        owner_id=self._owner_id,
                        workspace_id=self._workspace_id,
                        record_index=idx,
                        status="failed",
                        input_json=rec,
                        error_message=type(exc).__name__,
                    )
                )

        summary: dict[str, Any] = {
            k: round(sum(vals) / float(len(vals)), 4) for k, vals in numeric_acc.items() if vals
        }
        summary["p50_latency_ms"] = percentile(latencies, 50)
        summary["p95_latency_ms"] = percentile(latencies, 95)

        exp.completed_records = completed
        exp.failed_records = failed
        exp.summary_metrics_json = summary
        exp.status = "completed" if failed == 0 else "completed_with_errors"
        exp.completed_at = _utc_now()

        await self._outbox.enqueue(
            EventEnvelope(
                event_type="evaluation.completed" if failed == 0 else "evaluation.failed",
                owner_id=self._owner_id,
                workspace_id=self._workspace_id,
                aggregate_type="evaluation_experiment",
                aggregate_id=exp.id,
                payload={"completed": completed, "failed": failed},
            )
        )
        await self._session.commit()
        await self._session.refresh(exp)
        return ExperimentResponse.model_validate(exp)

    async def list_experiments(self) -> list[ExperimentResponse]:
        items = await self._repo.list_experiments()
        return [ExperimentResponse.model_validate(e) for e in items]

    async def get_experiment(self, experiment_id: str) -> ExperimentResponse:
        exp = await self._repo.get_experiment(experiment_id)
        if exp is None:
            raise NotFoundException(f"Experiment '{experiment_id}' not found.")
        return ExperimentResponse.model_validate(exp)

    async def get_experiment_results(self, experiment_id: str) -> list[dict[str, Any]]:
        rows = await self._repo.list_results(experiment_id)
        return [
            {
                "id": r.id,
                "record_index": r.record_index,
                "status": r.status,
                "input_json": r.input_json,
                "metrics_json": r.metrics_json,
                "latency_ms": r.latency_ms,
                "error_message": r.error_message,
            }
            for r in rows
        ]

    async def get_report(self, experiment_id: str, *, fmt: str = "json") -> Any:
        exp = await self.get_experiment(experiment_id)
        results = await self.get_experiment_results(experiment_id)
        if fmt == "csv":
            return generate_csv_report(results)
        return generate_json_report(experiment=exp.model_dump(), results=results)

    # --- Baselines & Comparison ---
    async def create_baseline(self, payload: BaselineCreateRequest) -> dict[str, Any]:
        exp = await self._repo.get_experiment(payload.experiment_id)
        if exp is None:
            raise NotFoundException(f"Experiment '{payload.experiment_id}' not found.")
        base = EvaluationBaselineRecord(
            id=f"ebl_{uuid4().hex}",
            owner_id=self._owner_id,
            workspace_id=self._workspace_id,
            name=payload.name.strip(),
            experiment_id=exp.id,
            dataset_id=exp.dataset_id,
            dataset_version=exp.dataset_version,
            metrics_snapshot_json=dict(exp.summary_metrics_json or {}),
        )
        await self._repo.add_baseline(base)
        await self._session.commit()
        return {"id": base.id, "name": base.name, "experiment_id": base.experiment_id}

    async def list_baselines(self) -> list[dict[str, Any]]:
        rows = await self._repo.list_baselines()
        return [
            {
                "id": r.id,
                "name": r.name,
                "experiment_id": r.experiment_id,
                "dataset_id": r.dataset_id,
                "dataset_version": r.dataset_version,
                "metrics_snapshot_json": r.metrics_snapshot_json,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ]

    async def compare(self, payload: CompareRequest) -> dict[str, Any]:
        base = await self._repo.get_baseline(payload.baseline_id)
        exp = await self._repo.get_experiment(payload.experiment_id)
        if base is None or exp is None:
            raise NotFoundException("Baseline or experiment not found.")
        result = detect_regressions(
            baseline_dataset_id=base.dataset_id,
            baseline_dataset_version=base.dataset_version,
            current_dataset_id=exp.dataset_id,
            current_dataset_version=exp.dataset_version,
            baseline_metrics=base.metrics_snapshot_json or {},
            current_metrics=exp.summary_metrics_json or {},
            warn_threshold=self._settings.eval_regression_warn_threshold,
            fail_threshold=self._settings.eval_regression_fail_threshold,
        )
        for reg in result.get("regressions", []):
            await self._repo.add_regression(
                EvaluationRegressionRecord(
                    id=f"reg_{uuid4().hex}",
                    owner_id=self._owner_id,
                    workspace_id=self._workspace_id,
                    baseline_id=base.id,
                    experiment_id=exp.id,
                    metric_name=reg["metric_name"],
                    baseline_value=int(reg["baseline_value"] * 10000),
                    current_value=int(reg["current_value"] * 10000),
                    delta=int(reg["delta"] * 10000),
                    severity=reg["severity"],
                )
            )
        if result.get("regressions"):
            await self._outbox.enqueue(
                EventEnvelope(
                    event_type="evaluation.regression.detected",
                    owner_id=self._owner_id,
                    workspace_id=self._workspace_id,
                    aggregate_type="evaluation_experiment",
                    aggregate_id=exp.id,
                    payload={"count": len(result["regressions"])},
                )
            )
        await self._session.commit()
        return result

    async def list_regressions(self) -> list[dict[str, Any]]:
        rows = await self._repo.list_regressions()
        return [
            {
                "id": r.id,
                "baseline_id": r.baseline_id,
                "experiment_id": r.experiment_id,
                "metric_name": r.metric_name,
                "baseline_value": r.baseline_value / 10000.0,
                "current_value": r.current_value / 10000.0,
                "delta": r.delta / 10000.0,
                "severity": r.severity,
            }
            for r in rows
        ]

    # --- Human Reviews ---
    async def submit_review(self, result_id: str, payload: ReviewCreateRequest) -> dict[str, Any]:
        res = await self._repo.get_result(result_id)
        if res is None:
            raise NotFoundException(f"Evaluation result '{result_id}' not found.")
        rev = EvaluationReviewRecord(
            id=f"rev_{uuid4().hex}",
            result_id=result_id,
            owner_id=self._owner_id,
            workspace_id=self._workspace_id,
            reviewer_id=self._owner_id,
            decision=payload.decision,
            corrected_label=payload.corrected_label,
            comment=payload.comment,
        )
        await self._repo.add_review(rev)
        await self._outbox.enqueue(
            EventEnvelope(
                event_type="evaluation.review.completed",
                owner_id=self._owner_id,
                workspace_id=self._workspace_id,
                aggregate_type="evaluation_result",
                aggregate_id=result_id,
                payload={"decision": payload.decision},
            )
        )
        await self._session.commit()
        return {"id": rev.id, "result_id": result_id, "decision": rev.decision}

    async def list_reviews(self, *, result_id: str | None = None) -> list[dict[str, Any]]:
        rows = await self._repo.list_reviews(result_id=result_id)
        return [
            {
                "id": r.id,
                "result_id": r.result_id,
                "reviewer_id": r.reviewer_id,
                "decision": r.decision,
                "corrected_label": r.corrected_label,
                "comment": r.comment,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ]

    async def get_analytics(self) -> dict[str, Any]:
        return {"workspace_id": self._workspace_id, **(await self._repo.get_analytics())}
