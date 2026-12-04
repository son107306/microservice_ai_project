"""Optional opt-in integration installer for Week 6. Default: preview only.
Run from project root: python -m quality.install_worker [--apply]
"""
import argparse
import ast
import difflib
import shutil
from pathlib import Path
from datetime import datetime


def replace_once(text, old, new, path):
    if text.count(old) != 1:
        raise ValueError(f"Anchor mismatch in {path}; no changes written.")
    return text.replace(old, new, 1)



def read_source(path):
    raw = path.read_bytes()

    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return path.read_text(encoding="utf-16")

    return path.read_text(encoding="utf-8-sig")


def propose(root):
    files = ["worker/tasks.py", "worker/Dockerfile", "requirements.txt", "docker-compose.yml"]
    original = {name: read_source(root/name) for name in files}
    changes = dict(original)
    p = "worker/tasks.py"
    s = changes[p]
    if "from quality.worker_bridge import" in s:
        raise ValueError("Quality integration appears to exist already; no changes written.")
    anchor = "from llm_adapter import MultiLLMAdapter, QuizPayload, QuizQuestion"
    s = replace_once(s, anchor, anchor + "\nfrom quality.worker_bridge import prepare_quality, check_quality, save_quality_reports", p)
    anchor = "        chunk_allocations = allocate_chunks(\n"
    s = replace_once(s, anchor, '''        # Quality blueprint: plan before generating questions.
        quality_context = prepare_quality(
            extracted_text, num_questions, difficulty,
            focus_topics, custom_prompt, provider
        )
        quality_blueprint = quality_context[1]
        generation_prompt = custom_prompt
        if quality_blueprint is not None:
            generation_prompt = (custom_prompt or "") + "\\n" + quality_blueprint.instruction()

''' + anchor, p)
    if s.count("custom_prompt=custom_prompt,") != 2:
        raise ValueError(f"Expected exactly two generation calls in {p}; no changes written.")
    s = s.replace("custom_prompt=custom_prompt,", "custom_prompt=generation_prompt,")
    anchor = "        new_quiz = Quiz(\n"
    s = replace_once(s, anchor, '''        # Evaluate and regenerate rejected questions before writing any Quiz row.
        payload, quality_reports = check_quality(
            payload, num_questions, provider, quality_context, adapter
        )
        save_quality_reports(job.id, quality_reports)
        last_quality_report = quality_reports[-1]
        if provider == "mock":
            if last_quality_report.status != "not_assessed":
                raise ValueError("Quiz Mock không đạt cấu trúc.")
        elif not last_quality_report.passed:
            raise ValueError("Quiz chưa đạt kiểm định chất lượng; xem báo cáo nội bộ.")

''' + anchor, p)
    ast.parse(s)
    changes[p] = s
    p = "worker/Dockerfile"
    if "COPY quality/" in changes[p]:
        raise ValueError("Dockerfile already copies quality; inspect manually.")
    changes[p] = replace_once(changes[p], "COPY llm_adapter.py .", "COPY llm_adapter.py .\nCOPY quality/ quality/", p)
    p = "requirements.txt"
    if not any(line.strip().lower().startswith("sympy") for line in changes[p].splitlines()):
        changes[p] = changes[p].rstrip() + "\nsympy>=1.13,<2\n"
    p = "docker-compose.yml"
    marker = "  worker-service:\n"
    if changes[p].count(marker) != 1:
        raise ValueError("Cannot identify worker-service; no changes written.")
    before, after = changes[p].split(marker)
    after = replace_once(after, "      - shared_uploads:/app/storage/uploads",
                         "      - shared_uploads:/app/storage/uploads\n      - ./test_outputs/week7/quality_reports:/app/test_outputs/week7/quality_reports", p)
    changes[p] = before + marker + after
    return original, changes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="Write changes after backup")
    args = parser.parse_args()
    root = Path.cwd()
    try:
        original, changes = propose(root)
    except (OSError, ValueError, SyntaxError) as exc:
        print(f"STOP: {exc}")
        return 1
    for path, content in changes.items():
        if content != original[path]:
            print("".join(difflib.unified_diff(original[path].splitlines(True), content.splitlines(True),
                                          fromfile=path, tofile=path+" (quality)")))
    if not args.apply:
        print("Preview only. No files modified. Use --apply only after checking the diff.")
        return 0
    backup = root / "test_outputs/week7/backups" / datetime.now().strftime("quality-%Y%m%d-%H%M%S-%f")
    for path in changes:
        target = backup/path
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(root/path, target)
    try:
        for path, content in changes.items():
            if content != original[path]:
                # Preserve BOM and newline style when possible.
                raw = (backup/path).read_bytes()
                encoding = "utf-8-sig" if raw.startswith(b"\xef\xbb\xbf") else "utf-8"
                newline = "\r\n" if b"\r\n" in raw else "\n"
                with (root/path).open("w", encoding=encoding, newline=newline) as handle:
                    handle.write(content)
    except Exception:
        for path in changes:
            shutil.copy2(backup/path, root/path)
        raise
    print(f"Changes applied. Backups: {backup}")
    print("No Docker commands executed, no database or Git changes committed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
