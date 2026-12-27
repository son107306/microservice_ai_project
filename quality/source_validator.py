"""Retrieve source windows; verify quoted evidence literally, ignoring whitespace only."""
import re
from dataclasses import dataclass

MAX_SOURCE_CHARS = 120_000


@dataclass(frozen=True)
class SourceBlock:
    id: str
    text: str
    start: int
    end: int


def normalize_whitespace(text):
    return " ".join(text.split())


def make_blocks(text, size=3500, overlap=350):
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Source text is empty")
    if len(text) > MAX_SOURCE_CHARS:
        raise ValueError(
            "Nội dung tài liệu vượt quá giới hạn 120.000 ký tự; "
            "vui lòng tách theo chương hoặc rút gọn tài liệu."
        )
    if not 0 <= overlap < size:
        raise ValueError("Invalid block size/overlap")
    result = []
    start = 0
    while start < len(text):
        end = min(start + size, len(text))
        result.append(SourceBlock(f"S{len(result)+1}", text[start:end], start, end))
        if end == len(text):
            break
        start = end - overlap
    return result


def tokens(text):
    return set(re.findall(r"\w+", text.casefold()))


def retrieve(blocks, query, limit=4):
    words = tokens(query)
    def score(block):
        terms = tokens(block.text)
        return len(words & terms) / max(1, len(words))
    return sorted(blocks, key=score, reverse=True)[:limit]


def evidence_exists(blocks, block_id, quote):
    if not isinstance(quote, str):
        return False
    quote = normalize_whitespace(quote)
    if len(quote) < 12 or len(quote) > 800:
        return False
    return any(b.id == block_id and quote in normalize_whitespace(b.text) for b in blocks)
