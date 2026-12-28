from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.database.models import (
    EvaluationBaselineRecord,
    EvaluationDatasetRecord,
    EvaluationDatasetVersionRecord,
    EvaluationExperimentRecord,
    EvaluationRegressionRecord,
    EvaluationResultRecord,
    EvaluationReviewRecord,
)


class EvaluationRepository:
    """Owner/workspace-isolated PostgreSQL repository for Phase 12 evaluations."""

    def __init__(self, session: AsyncSession, *, owner_id: str, workspace_id: str) -> None:
        self._session = session
        self._owner_id = owner_id
        self._workspace_id = workspace_id

    # --- Datasets ---
    async def add_dataset(self, ds: EvaluationDatasetRecord) -> EvaluationDatasetRecord:
        self._session.add(ds)
        await self._session.flush()
        await self._session.refresh(ds)
        return ds

    async def get_dataset(self, dataset_id: str) -> EvaluationDatasetRecord | None:
        stmt = select(EvaluationDatasetRecord).where(
            EvaluationDatasetRecord.id == dataset_id,
            EvaluationDatasetRecord.owner_id == self._owner_id,
            EvaluationDatasetRecord.workspace_id == self._workspace_id,
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def list_datasets(self, *, limit: int = 50) -> list[EvaluationDatasetRecord]:
        stmt = (
            select(EvaluationDatasetRecord)
            .where(
                EvaluationDatasetRecord.owner_id == self._owner_id,
                EvaluationDatasetRecord.workspace_id == self._workspace_id,
            )
            .order_by(EvaluationDatasetRecord.created_at.desc())
            .limit(limit)
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def add_dataset_version(
        self, ver: EvaluationDatasetVersionRecord
    ) -> EvaluationDatasetVersionRecord:
        self._session.add(ver)
        await self._session.flush()
        await self._session.refresh(ver)
        return ver

    async def get_dataset_version(
        self, dataset_id: str, version: int
    ) -> EvaluationDatasetVersionRecord | None:
        stmt = select(EvaluationDatasetVersionRecord).where(
            EvaluationDatasetVersionRecord.dataset_id == dataset_id,
            EvaluationDatasetVersionRecord.version == version,
            EvaluationDatasetVersionRecord.owner_id == self._owner_id,
            EvaluationDatasetVersionRecord.workspace_id == self._workspace_id,
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    # --- Experiments ---
    async def add_experiment(self, exp: EvaluationExperimentRecord) -> EvaluationExperimentRecord:
        self._session.add(exp)
        await self._session.flush()
        await self._session.refresh(exp)
        return exp

    async def get_experiment(self, experiment_id: str) -> EvaluationExperimentRecord | None:
        stmt = select(EvaluationExperimentRecord).where(
            EvaluationExperimentRecord.id == experiment_id,
            EvaluationExperimentRecord.owner_id == self._owner_id,
            EvaluationExperimentRecord.workspace_id == self._workspace_id,
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def list_experiments(self, *, limit: int = 50) -> list[EvaluationExperimentRecord]:
        stmt = (
            select(EvaluationExperimentRecord)
            .where(
                EvaluationExperimentRecord.owner_id == self._owner_id,
                EvaluationExperimentRecord.workspace_id == self._workspace_id,
            )
            .order_by(EvaluationExperimentRecord.created_at.desc())
            .limit(limit)
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def add_result(self, res: EvaluationResultRecord) -> EvaluationResultRecord:
        self._session.add(res)
        await self._session.flush()
        return res

    async def list_results(self, experiment_id: str, *, limit: int = 500) -> list[EvaluationResultRecord]:
        stmt = (
            select(EvaluationResultRecord)
            .where(
                EvaluationResultRecord.experiment_id == experiment_id,
                EvaluationResultRecord.owner_id == self._owner_id,
                EvaluationResultRecord.workspace_id == self._workspace_id,
            )
            .order_by(EvaluationResultRecord.record_index.asc())
            .limit(limit)
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def get_result(self, result_id: str) -> EvaluationResultRecord | None:
        stmt = select(EvaluationResultRecord).where(
            EvaluationResultRecord.id == result_id,
            EvaluationResultRecord.owner_id == self._owner_id,
            EvaluationResultRecord.workspace_id == self._workspace_id,
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    # --- Baselines & Regressions ---
    async def add_baseline(self, rec: EvaluationBaselineRecord) -> EvaluationBaselineRecord:
        self._session.add(rec)
        await self._session.flush()
        await self._session.refresh(rec)
        return rec

    async def get_baseline(self, baseline_id: str) -> EvaluationBaselineRecord | None:
        stmt = select(EvaluationBaselineRecord).where(
            EvaluationBaselineRecord.id == baseline_id,
            EvaluationBaselineRecord.owner_id == self._owner_id,
            EvaluationBaselineRecord.workspace_id == self._workspace_id,
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def list_baselines(self) -> list[EvaluationBaselineRecord]:
        stmt = (
            select(EvaluationBaselineRecord)
            .where(
                EvaluationBaselineRecord.owner_id == self._owner_id,
                EvaluationBaselineRecord.workspace_id == self._workspace_id,
            )
            .order_by(EvaluationBaselineRecord.created_at.desc())
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def delete_baseline(self, baseline_id: str) -> bool:
        res = await self._session.execute(
            delete(EvaluationBaselineRecord).where(
                EvaluationBaselineRecord.id == baseline_id,
                EvaluationBaselineRecord.owner_id == self._owner_id,
                EvaluationBaselineRecord.workspace_id == self._workspace_id,
            )
        )
        return (res.rowcount or 0) > 0

    async def add_regression(self, rec: EvaluationRegressionRecord) -> EvaluationRegressionRecord:
        self._session.add(rec)
        await self._session.flush()
        return rec

    async def list_regressions(self, *, limit: int = 50) -> list[EvaluationRegressionRecord]:
        stmt = (
            select(EvaluationRegressionRecord)
            .where(
                EvaluationRegressionRecord.owner_id == self._owner_id,
                EvaluationRegressionRecord.workspace_id == self._workspace_id,
            )
            .order_by(EvaluationRegressionRecord.created_at.desc())
            .limit(limit)
        )
        return list((await self._session.execute(stmt)).scalars().all())

    # --- Reviews ---
    async def add_review(self, rec: EvaluationReviewRecord) -> EvaluationReviewRecord:
        self._session.add(rec)
        await self._session.flush()
        await self._session.refresh(rec)
        return rec

    async def list_reviews(self, *, result_id: str | None = None, limit: int = 50) -> list[EvaluationReviewRecord]:
        stmt = select(EvaluationReviewRecord).where(
            EvaluationReviewRecord.owner_id == self._owner_id,
            EvaluationReviewRecord.workspace_id == self._workspace_id,
        )
        if result_id:
            stmt = stmt.where(EvaluationReviewRecord.result_id == result_id)
        stmt = stmt.order_by(EvaluationReviewRecord.created_at.desc()).limit(limit)
        return list((await self._session.execute(stmt)).scalars().all())

    async def get_analytics(self) -> dict:
        ds_cnt = int(
            (
                await self._session.execute(
                    select(func.count(EvaluationDatasetRecord.id)).where(
                        EvaluationDatasetRecord.owner_id == self._owner_id,
                        EvaluationDatasetRecord.workspace_id == self._workspace_id,
                    )
                )
            ).scalar_one()
            or 0
        )
        exp_rows = (
            await self._session.execute(
                select(EvaluationExperimentRecord.status, func.count(EvaluationExperimentRecord.id))
                .where(
                    EvaluationExperimentRecord.owner_id == self._owner_id,
                    EvaluationExperimentRecord.workspace_id == self._workspace_id,
                )
                .group_by(EvaluationExperimentRecord.status)
            )
        ).all()
        reg_cnt = int(
            (
                await self._session.execute(
                    select(func.count(EvaluationRegressionRecord.id)).where(
                        EvaluationRegressionRecord.owner_id == self._owner_id,
                        EvaluationRegressionRecord.workspace_id == self._workspace_id,
                    )
                )
            ).scalar_one()
            or 0
        )
        rev_cnt = int(
            (
                await self._session.execute(
                    select(func.count(EvaluationReviewRecord.id)).where(
                        EvaluationReviewRecord.owner_id == self._owner_id,
                        EvaluationReviewRecord.workspace_id == self._workspace_id,
                    )
                )
            ).scalar_one()
            or 0
        )
        exp_map = {str(r[0]): int(r[1]) for r in exp_rows}
        return {
            "total_datasets": ds_cnt,
            "total_experiments": sum(exp_map.values()),
            "experiments_by_status": exp_map,
            "total_regressions": reg_cnt,
            "total_reviews": rev_cnt,
        }
