"""Bounded multi-item evaluation; retain single-item validation and fail closed."""
import json
import hashlib
from copy import deepcopy
import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from .llm_evaluator import (JsonJudge, JudgeError, BATCH_PROMPT, assess_item,
                            judge_concurrency, validate_item_result)
from .source_validator import retrieve


def _config(name, default, low, high):
    try:
        return min(high, max(low, int(os.getenv(name, str(default)))))
    except ValueError:
        return default


def _data(entries, blueprint):
    sources = {}
    items = []
    for index, question, context, expected in entries:
        for block in context:
            sources[block.id] = asdict(block)
        items.append({"id": index, "question": {k: getattr(question, k) for k in
                      ("question", "options", "correct_answer", "explanation")},
                      "source_ids": [b.id for b in context], "expected_difficulty": expected})
    return {"items": items, "sources": list(sources.values()),
            "topics": [asdict(t) for t in blueprint.topics], "focus": blueprint.focus,
            "custom_prompt": blueprint.custom_prompt}


def _size(entries, blueprint):
    return len(BATCH_PROMPT.encode('utf-8')) + len(json.dumps(_data(entries, blueprint), ensure_ascii=False).encode('utf-8'))


def _validate(raw, entries, blueprint):
    expected = {e[0]: e for e in entries}
    out = {}
    try:
        if not isinstance(raw, dict) or not isinstance(raw.get('assessments'), list):
            raise ValueError()
        for row in raw['assessments']:
            index = row['id']
            if type(index) is not int or index not in expected or index in out:
                raise ValueError()
            out[index] = validate_item_result(row['assessment'], expected[index][2], blueprint)
        if set(out) != set(expected):
            raise ValueError()
    except (JudgeError, TypeError, ValueError, KeyError, AttributeError):
        raise JudgeError('Invalid batch assessment schema') from None
    return out


def _evaluate(entries, blueprint, judge):
    if len(entries) == 1:
        i, q, context, expected = entries[0]
        yield i, q, assess_item(judge, q, context, blueprint, expected)
        return
    print(f'[QUALITY] Batch evaluation: {len(entries)} items', flush=True)
    try:
        out = _validate(judge(BATCH_PROMPT, _data(entries, blueprint)), entries, blueprint)
    except JudgeError as exc:
        reason = str(exc)
        # Only split size/output failures. Do not amplify rate limits or outages.
        if not (reason == 'Invalid batch assessment schema' or reason == 'Judge HTTP 413'
                or reason == 'Judge unavailable or invalid output (JSONDecodeError)'):
            raise
        print('[QUALITY] Batch invalid/too large; split into smaller groups', flush=True)
        mid = len(entries)//2
        yield from _evaluate(entries[:mid], blueprint, judge)
        yield from _evaluate(entries[mid:], blueprint, judge)
        return
    for i, q, _, _ in entries:
        yield i, q, out[i]


def _assess_groups(entries, blueprint, judge):
    """Batch only entries that still require a judge call."""
    if isinstance(judge, JsonJudge) and (judge.provider == "anthropic" or judge.is_deepseek):
        default = 5
    else:
        default = 1
    size = _config('QUALITY_BATCH_SIZE', default, 1, 5) if isinstance(judge, JsonJudge) else 1
    budget = _config('QUALITY_BATCH_MAX_BYTES', 48000, 8000, 96000)
    groups = []
    pending = []
    for entry in entries:
        if pending and (len(pending) >= size or _size(pending + [entry], blueprint) > budget):
            groups.append(pending)
            pending = []
        pending.append(entry)
    if pending:
        groups.append(pending)
    workers = min(judge_concurrency(judge), len(groups))
    if workers <= 1:
        for group in groups:
            yield from _evaluate(group, blueprint, judge)
        return
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(lambda g=group: list(_evaluate(g, blueprint, judge))) for group in groups]
        for future in futures:
            yield from future.result()


def _assessment_key(entry, blueprint, judge):
    # The memo is in-memory and scoped to one repair operation. Include all
    # per-item inputs, original position, retrieved source text and judge identity.
    # Do not include API keys. A future cross-provider fallback should maintain
    # separate judge identities or disable reuse if the actual provider changes.
    data = {"item": _data([entry], blueprint), "blueprint": asdict(blueprint),
            "judge": [id(judge), getattr(judge, "provider", None),
                      getattr(judge, "model", None), getattr(judge, "base_url", None)]}
    raw = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def iter_assessments(payload, blocks, blueprint, judge, *, memo=None, stats=None):
    """Evaluate misses in batches, yield in order, and optionally reuse clean items.

    Only the quality gate owns the temporary memo and decides which results to
    retain. Returned objects never alias the memo. Whole-quiz checks run outside
    this function and are never reused here.
    """
    blocks = list(blocks)
    entries = []
    misses = []
    hits = {}
    keys = {}
    for i, q in enumerate(payload.questions, 1):
        context = retrieve(blocks, q.question + ' ' + ' '.join(q.options) + ' ' + blueprint.focus)
        entry = (i, q, context, blueprint.expected_difficulties[i-1])
        entries.append(entry)
        if memo is not None:
            key = keys[i] = _assessment_key(entry, blueprint, judge)
            saved = memo.get(i)
            if saved is not None and saved[0] == key:
                try:
                    checked = validate_item_result(deepcopy(saved[1]), context, blueprint)
                    if checked["evidence_verified"]:
                        hits[i] = checked
                        continue
                except JudgeError:
                    pass
            memo.pop(i, None)
        misses.append(entry)

    fresh = _assess_groups(misses, blueprint, judge)
    if hits:
        print(f"[QUALITY] Item reuse: {len(hits)} unchanged assessments; {len(misses)} require evaluation", flush=True)
    for i, q, _, _ in entries:
        if i in hits:
            item = hits[i]
            kind = "reused_items"
        else:
            actual, _, item = next(fresh)
            if actual != i:
                raise JudgeError("Assessment order mismatch")
            kind = "fresh_items"
        if memo is not None:
            memo[i] = (keys[i], deepcopy(item))
        if stats is not None:
            stats[kind] = stats.get(kind, 0) + 1
        yield i, q, item
