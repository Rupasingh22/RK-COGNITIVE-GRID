import csv
import io
from typing import Any


def generate_json_report(
    *,
    experiment: dict[str, Any],
    results: list[dict[str, Any]],
    regressions: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return {
        "experiment": experiment,
        "summary_metrics": experiment.get("summary_metrics_json", {}),
        "total_results": len(results),
        "failed_results": sum(1 for r in results if r.get("status") == "failed"),
        "regressions": regressions or [],
        "results": results,
    }


def generate_csv_report(results: list[dict[str, Any]]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["record_index", "status", "latency_ms", "metrics_json", "error_message"])
    for r in results:
        writer.writerow(
            [
                r.get("record_index", ""),
                r.get("status", ""),
                r.get("latency_ms", ""),
                str(r.get("metrics_json", {})),
                r.get("error_message", "") or "",
            ]
        )
    return buf.getvalue()
