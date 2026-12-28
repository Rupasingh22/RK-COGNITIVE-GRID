import re

_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_MULTI_SPACES_RE = re.compile(r"[ \t\f\v]+")
_MULTI_NEWLINES_RE = re.compile(r"\n{3,}")
_WORD_RE = re.compile(r"\b\w+\b", re.UNICODE)

_EN_STOPWORDS = frozenset(
    {"the", "and", "of", "to", "in", "is", "for", "with", "that", "on", "are", "as", "by", "this", "from"}
)


def normalize_text(raw: str, *, preserve_line_breaks: bool = True) -> str:
    """Remove unwanted control chars and normalize whitespace while preserving punctuation."""
    if not raw:
        return ""
    text = raw.replace("\r\n", "\n").replace("\r", "\n")
    text = _CONTROL_CHARS_RE.sub("", text)
    if preserve_line_breaks:
        lines = [_MULTI_SPACES_RE.sub(" ", line).strip() for line in text.split("\n")]
        text = "\n".join(lines)
        text = _MULTI_NEWLINES_RE.sub("\n\n", text)
    else:
        text = _MULTI_SPACES_RE.sub(" ", text.replace("\n", " "))
    return text.strip()


def normalize_metadata_str(value: object | None, *, max_len: int = 512) -> str | None:
    if value is None:
        return None
    cleaned = normalize_text(str(value), preserve_line_breaks=False)
    if not cleaned:
        return None
    return cleaned[:max_len]


def count_words(text: str) -> int:
    if not text:
        return 0
    return len(_WORD_RE.findall(text))


def detect_language_hint(text: str) -> str | None:
    """Conservative, dependency-free language hint; returns None when uncertain."""
    words = [w.lower() for w in _WORD_RE.findall(text[:4000])]
    if len(words) < 20:
        return None
    en_hits = sum(1 for w in words if w in _EN_STOPWORDS)
    if en_hits / len(words) >= 0.12:
        return "en"
    return None
