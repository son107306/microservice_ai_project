"""Local, expiring cache of validated blueprints; never caches quiz approval."""
import hashlib
import json
import os
import tempfile
import time
from dataclasses import asdict
from pathlib import Path

from .difficulty_evaluator import difficulty_plan
from .llm_evaluator import JsonJudge
from .quiz_blueprint import Blueprint, Topic, create_blueprint
from .source_validator import evidence_exists

# Bump when blueprint planning, source segmentation or validation changes.
CACHE_VERSION = 1


def _fingerprint(blocks, count, difficulty, focus, custom_prompt, judge):
    # No API key or raw source is stored in the filename or metadata.
    data = {"version": CACHE_VERSION, "sources": [asdict(b) for b in blocks],
            "count": count, "difficulty": difficulty, "focus": focus,
            "custom_prompt": custom_prompt, "provider": judge.provider,
            "model": judge.model, "base_url": (judge.base_url or "").rstrip("/")}
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False,
                                     separators=(",", ":")).encode("utf-8")).hexdigest()


def _validate(raw, blocks, count, difficulty, focus, custom_prompt):
    if not isinstance(raw, dict) or type(raw.get("count")) is not int:
        raise ValueError("invalid cache shape")
    if (raw["count"], raw["difficulty"], raw["focus"], raw["custom_prompt"]) != (count, difficulty, focus, custom_prompt):
        raise ValueError("cache config mismatch")
    plan = difficulty_plan(count, difficulty)
    if raw["expected_difficulties"] != plan:
        raise ValueError("cache difficulty mismatch")
    items = raw["topics"]
    if not isinstance(items, list) or not 1 <= len(items) <= min(6, count):
        raise ValueError("invalid topics")
    topics = []
    for i, item in enumerate(items, 1):
        t = Topic(**item)
        if (t.id != f"T{i}" or not isinstance(t.name, str) or not t.name.strip()
                or type(t.target) is not int or t.target < 1
                or not isinstance(t.block_id, str)
                or not evidence_exists(blocks, t.block_id, t.quote)):
            raise ValueError("invalid cached topic")
        topics.append(t)
    if sum(t.target for t in topics) != count or len({t.name.strip().casefold() for t in topics}) != len(topics):
        raise ValueError("invalid allocation")
    return Blueprint(count, difficulty, focus, custom_prompt, tuple(topics), tuple(plan))


def cached_blueprint(blocks, count, difficulty, focus, custom_prompt, judge):
    blocks = list(blocks)
    focus, custom_prompt = focus or "", custom_prompt or ""
    # Injected/fake judges do not populate the real cache.
    if not isinstance(judge, JsonJudge):
        return create_blueprint(blocks, count, difficulty, focus, custom_prompt, judge)
    try:
        ttl = int(os.getenv("QUALITY_BLUEPRINT_CACHE_TTL_SECONDS", "86400"))
    except ValueError:
        ttl = 0
    if ttl <= 0:
        return create_blueprint(blocks, count, difficulty, focus, custom_prompt, judge)
    key = _fingerprint(blocks, count, difficulty, focus, custom_prompt, judge)
    directory = Path(os.getenv("QUALITY_BLUEPRINT_CACHE_DIR") or
                     (Path(os.getenv("QUALITY_REPORT_DIR", "test_outputs/week7/quality_reports")) / "blueprint_cache"))
    path = directory / (key + ".json")
    try:
        # A corrupt or unusually large cache file is simply a miss.
        if path.stat().st_size > 128_000:
            raise ValueError("cache too large")
        entry = json.loads(path.read_text(encoding="utf-8"))
        age = time.time() - entry["created_at"]
        if entry["version"] != CACHE_VERSION or entry["key"] != key or not 0 <= age < ttl:
            raise ValueError("stale or mismatched cache")
        blueprint = _validate(entry["blueprint"], blocks, count, difficulty, focus, custom_prompt)
        print("[QUALITY] Blueprint cache HIT", flush=True)
        return blueprint
    except FileNotFoundError:
        pass
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError):
        print("[QUALITY] Blueprint cache invalid/expired; rebuild", flush=True)
    print("[QUALITY] Blueprint cache MISS", flush=True)
    result = create_blueprint(blocks, count, difficulty, focus, custom_prompt, judge)
    # JSON roundtrip normalizes tuples to lists for the same validation as on reads.
    raw = json.loads(json.dumps(asdict(result), ensure_ascii=False))
    _validate(raw, blocks, count, difficulty, focus, custom_prompt)
    temp = None
    try:
        directory.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=directory,
                                         prefix=".blueprint-", suffix=".tmp", delete=False) as f:
            temp = Path(f.name)
            json.dump({"version": CACHE_VERSION, "key": key, "created_at": time.time(),
                       "blueprint": raw}, f, ensure_ascii=False)
        os.replace(temp, path)
        print("[QUALITY] Blueprint cache SAVED", flush=True)
    except OSError:
        print("[QUALITY] Blueprint cache write unavailable; continue without cache", flush=True)
    finally:
        if temp is not None:
            try:
                temp.unlink(missing_ok=True)
            except OSError:
                pass
    return result
