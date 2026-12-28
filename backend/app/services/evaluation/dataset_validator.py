import hashlib
import json
from typing import Any

SUPPORTED_DATASET_TYPES = frozenset(
    {
        "rag_qa",
        "retrieval",
        "citation",
        "knowledge_graph",
        "search",
        "multimodal",
        "safety",
        "provider_reliability",
    }
)


def compute_dataset_hash(records: list[dict[str, Any]]) -> str:
    canonical = json.dumps(records, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def validate_dataset_records(
    *,
    dataset_type: str,
    records: list[dict[str, Any]],
    max_records: int = 500,
) -> tuple[list[dict[str, Any]], list[str]]:
    errors: list[str] = []
    if dataset_type not in SUPPORTED_DATASET_TYPES:
        return [], [f"Unsupported dataset_type '{dataset_type}'."]
    if not records:
        return [], ["Dataset must contain at least one record."]
    if len(records) > max_records:
        return [], [f"Dataset exceeds max record limit ({max_records})."]

    validated: list[dict[str, Any]] = []
    for idx, rec in enumerate(records):
        if not isinstance(rec, dict):
            errors.append(f"Record {idx} must be a JSON object.")
            continue
        if dataset_type in {"rag_qa", "retrieval", "citation", "search", "safety"}:
            if not str(rec.get("question") or rec.get("query") or "").strip():
                errors.append(f"Record {idx} requires non-empty 'question' or 'query'.")
                continue
        if dataset_type == "multimodal":
            if "expected_extracted_text" not in rec:
                errors.append(f"Record {idx} requires 'expected_extracted_text'.")
                continue
        validated.append(dict(rec))
    return validated, errors
