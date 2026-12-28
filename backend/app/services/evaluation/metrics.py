import math
from typing import Sequence


def precision_at_k(retrieved: Sequence[str], relevant: set[str], k: int) -> float:
    if k <= 0 or not retrieved:
        return 0.0
    top = list(retrieved)[:k]
    hits = sum(1 for item in top if item in relevant)
    return hits / float(k)


def recall_at_k(retrieved: Sequence[str], relevant: set[str], k: int) -> float:
    if k <= 0 or not relevant:
        return 0.0
    top = list(retrieved)[:k]
    hits = sum(1 for item in top if item in relevant)
    return hits / float(len(relevant))


def f1_at_k(retrieved: Sequence[str], relevant: set[str], k: int) -> float:
    p = precision_at_k(retrieved, relevant, k)
    r = recall_at_k(retrieved, relevant, k)
    if p + r == 0.0:
        return 0.0
    return (2.0 * p * r) / (p + r)


def hit_rate_at_k(retrieved: Sequence[str], relevant: set[str], k: int) -> float:
    if k <= 0 or not relevant:
        return 0.0
    return 1.0 if any(item in relevant for item in list(retrieved)[:k]) else 0.0


def mrr(retrieved: Sequence[str], relevant: set[str]) -> float:
    for rank, item in enumerate(retrieved, start=1):
        if item in relevant:
            return 1.0 / float(rank)
    return 0.0


def average_precision(retrieved: Sequence[str], relevant: set[str]) -> float:
    if not relevant:
        return 0.0
    hits = 0
    prec_sum = 0.0
    for rank, item in enumerate(retrieved, start=1):
        if item in relevant:
            hits += 1
            prec_sum += hits / float(rank)
    return prec_sum / float(len(relevant))


def ndcg_at_k(retrieved: Sequence[str], relevant: set[str], k: int) -> float:
    if k <= 0 or not relevant:
        return 0.0
    top = list(retrieved)[:k]
    dcg = sum((1.0 / math.log2(rank + 1)) for rank, item in enumerate(top, start=1) if item in relevant)
    ideal_hits = min(len(relevant), k)
    idcg = sum(1.0 / math.log2(rank + 1) for rank in range(1, ideal_hits + 1))
    return (dcg / idcg) if idcg > 0.0 else 0.0


def set_precision_recall_f1(predicted: set[str], expected: set[str]) -> dict[str, float]:
    if not predicted and not expected:
        return {"precision": 1.0, "recall": 1.0, "f1": 1.0}
    if not predicted or not expected:
        return {"precision": 0.0, "recall": 0.0, "f1": 0.0}
    tp = len(predicted & expected)
    p = tp / float(len(predicted))
    r = tp / float(len(expected))
    f1 = (2.0 * p * r / (p + r)) if (p + r) > 0 else 0.0
    return {"precision": round(p, 4), "recall": round(r, 4), "f1": round(f1, 4)}


def _levenshtein(a: Sequence, b: Sequence) -> int:
    if len(a) < len(b):
        return _levenshtein(b, a)
    if not b:
        return len(a)
    prev = list(range(len(b) + 1))
    for i, item_a in enumerate(a, start=1):
        curr = [i]
        for j, item_b in enumerate(b, start=1):
            cost = 0 if item_a == item_b else 1
            curr.append(min(curr[j - 1] + 1, prev[j] + 1, prev[j - 1] + cost))
        prev = curr
    return prev[-1]


def character_error_rate(reference: str, hypothesis: str) -> float | None:
    ref = reference or ""
    if not ref:
        return None
    return round(_levenshtein(ref, hypothesis or "") / float(len(ref)), 4)


def word_error_rate(reference: str, hypothesis: str) -> float | None:
    ref_words = (reference or "").split()
    if not ref_words:
        return None
    hyp_words = (hypothesis or "").split()
    return round(_levenshtein(ref_words, hyp_words) / float(len(ref_words)), 4)


def citation_metrics(cited_ids: Sequence[str], valid_pool_ids: set[str], expected_ids: set[str]) -> dict[str, float]:
    cited_set = set(cited_ids)
    invalid_count = sum(1 for cid in cited_set if cid not in valid_pool_ids)
    invalid_rate = (invalid_count / float(len(cited_set))) if cited_set else 0.0
    prf = set_precision_recall_f1(cited_set & valid_pool_ids, expected_ids) if expected_ids else {"precision": 1.0 if not invalid_count else 0.0, "recall": 0.0, "f1": 0.0}
    return {
        "citation_precision": prf["precision"],
        "citation_recall": prf["recall"],
        "invalid_citation_rate": round(invalid_rate, 4),
    }


def percentile(values: Sequence[float], pct: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(round((pct / 100.0) * (len(ordered) - 1)))))
    return round(float(ordered[idx]), 2)
