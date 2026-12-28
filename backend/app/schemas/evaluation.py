from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class DatasetCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    description: str | None = None
    dataset_type: str = Field(default="rag_qa")
    records: list[dict[str, Any]] = Field(..., min_length=1)


class DatasetVersionCreateRequest(BaseModel):
    records: list[dict[str, Any]] = Field(..., min_length=1)


class DatasetResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    description: str | None = None
    dataset_type: str
    latest_version: int
    created_at: datetime
    updated_at: datetime


class ExperimentCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    description: str | None = None
    dataset_id: str
    dataset_version: int = 1
    evaluation_type: str = "rag_qa"
    config_json: dict[str, Any] = Field(default_factory=dict)


class ExperimentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    description: str | None = None
    dataset_id: str
    dataset_version: int
    evaluation_type: str
    provider: str
    model: str
    prompt_version: str
    status: str
    summary_metrics_json: dict[str, Any] = Field(default_factory=dict)
    total_records: int
    completed_records: int
    failed_records: int
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime


class BaselineCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    experiment_id: str


class CompareRequest(BaseModel):
    baseline_id: str
    experiment_id: str


class ReviewCreateRequest(BaseModel):
    decision: str = Field(..., pattern="^(approved|rejected|disputed)$")
    corrected_label: str | None = Field(default=None, max_length=128)
    comment: str | None = Field(default=None, max_length=1000)
