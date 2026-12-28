from typing import Any


def detect_regressions(
    *,
    baseline_dataset_id: str,
    baseline_dataset_version: int,
    current_dataset_id: str,
    current_dataset_version: int,
    baseline_metrics: dict[str, Any],
    current_metrics: dict[str, Any],
    warn_threshold: float = 0.05,
    fail_threshold: float = 0.15,
) -> dict[str, Any]:
    """Compare compatible experiment metrics against a baseline snapshot."""
    if baseline_dataset_id != current_dataset_id or baseline_dataset_version != current_dataset_version:
        return {
            "compatible": False,
            "reason": "Dataset ID or version mismatch; regression comparison rejected.",
            "regressions": [],
            "comparisons": {},
        }

    # Lower is better for error rates
    lower_is_better = {"cer", "wer", "invalid_citation_rate", "error_rate"}
    comparisons: dict[str, dict[str, Any]] = {}
    regressions: list[dict[str, Any]] = []

    for metric, base_val in baseline_metrics.items():
        curr_val = current_metrics.get(metric)
        if not isinstance(base_val, (int, float)) or not isinstance(curr_val, (int, float)):
            continue
        delta = round(float(curr_val) - float(base_val), 4)
        degradation = delta if metric in lower_is_better else -delta
        severity = "none"
        if degradation >= fail_threshold:
            severity = "failure"
        elif degradation >= warn_threshold:
            severity = "warning"
        comparisons[metric] = {
            "baseline": float(base_val),
            "current": float(curr_val),
            "delta": delta,
            "severity": severity,
        }
        if severity != "none":
            regressions.append(
                {
                    "metric_name": metric,
                    "baseline_value": float(base_val),
                    "current_value": float(curr_val),
                    "delta": delta,
                    "severity": severity,
                }
            )

    return {
        "compatible": True,
        "reason": None,
        "regressions": regressions,
        "comparisons": comparisons,
    }
