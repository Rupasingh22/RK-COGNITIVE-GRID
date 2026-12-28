import re

PHRASE_RE = re.compile(r'"([^"]+)"')
TOKEN_RE = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_\-]{1,}")

STOP_WORDS = frozenset(
    {
        "the",
        "and",
        "for",
        "with",
        "that",
        "this",
        "from",
        "are",
        "was",
        "were",
        "has",
        "have",
        "had",
        "not",
        "but",
        "you",
        "your",
        "our",
        "into",
        "about",
        "over",
        "under",
        "can",
        "will",
        "its",
        "all",
    }
)


def normalize_query(query: str, *, max_chars: int = 1000) -> str:
    """Clean whitespace and bound query length safely."""
    cleaned = " ".join((query or "").strip().split())
    return cleaned[:max_chars]


def extract_phrases(query: str) -> list[str]:
    return [m.group(1).strip() for m in PHRASE_RE.finditer(query or "") if m.group(1).strip()]


def tokenize_query(query: str, *, drop_stopwords: bool = True) -> list[str]:
    raw_tokens = [m.group(0).lower() for m in TOKEN_RE.finditer(query or "")]
    if not drop_stopwords:
        return list(dict.fromkeys(raw_tokens))
    filtered = [t for t in raw_tokens if t not in STOP_WORDS]
    return list(dict.fromkeys(filtered or raw_tokens))


def build_excerpt(text: str, terms: list[str], *, max_chars: int = 280) -> str:
    """Return a safe excerpt centered around the first matching query term."""
    clean = " ".join((text or "").split())
    if len(clean) <= max_chars:
        return clean
    lowered = clean.lower()
    best_pos = -1
    for term in terms:
        pos = lowered.find(term.lower())
        if pos != -1:
            best_pos = pos
            break
    if best_pos == -1:
        return clean[:max_chars].rstrip() + "..."
    start = max(0, best_pos - max_chars // 3)
    end = min(len(clean), start + max_chars)
    prefix = "..." if start > 0 else ""
    suffix = "..." if end < len(clean) else ""
    return f"{prefix}{clean[start:end].strip()}{suffix}"


def compute_lexical_score(
    *,
    query: str,
    terms: list[str],
    phrases: list[str],
    text: str,
    heading: str | None = None,
) -> tuple[float, float]:
    """Compute (base_keyword_score, heading_boost) deterministically."""
    if not text and not heading:
        return 0.0, 0.0
    text_l = (text or "").lower()
    heading_l = (heading or "").lower()
    score = 0.0
    heading_boost = 0.0

    q_l = (query or "").strip().lower()
    if q_l and q_l in text_l:
        score += 1.0
    if q_l and q_l in heading_l:
        heading_boost += 0.5

    for phrase in phrases:
        p_l = phrase.lower()
        if p_l in text_l:
            score += 0.8
        if p_l in heading_l:
            heading_boost += 0.4

    if terms:
        matched_terms = sum(1 for t in terms if t in text_l)
        term_ratio = matched_terms / len(terms)
        # Mild frequency signal capped for stability
        freq = sum(min(5, text_l.count(t)) for t in terms)
        score += term_ratio * 1.0 + min(0.5, freq * 0.05)

        heading_matches = sum(1 for t in terms if t in heading_l)
        if heading_matches:
            heading_boost += (heading_matches / len(terms)) * 0.35

    return score, heading_boost
