"""Offline invocation against a saved Quiz API JSON and the original source text."""
import argparse
import json
from pathlib import Path
from types import SimpleNamespace
from .worker_bridge import prepare_quality
from .quality_gate import assess_quiz, assess_mock, QualityReport
from .llm_evaluator import JudgeError


def main():
    parser = argparse.ArgumentParser(description="Quiz Quality Assurance prototype")
    parser.add_argument("--quiz", required=True, help="JSON from GET /api/v1/quizzes/{id}")
    parser.add_argument("--source", help="Original extracted UTF-8 source text")
    parser.add_argument("--count", type=int, required=True)
    parser.add_argument("--difficulty", choices=["easy", "medium", "hard", "progressive"], default="progressive")
    parser.add_argument("--focus", default="")
    parser.add_argument("--prompt", default="")
    parser.add_argument("--mock", action="store_true", help="Structure only; never academic approval")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    data = json.loads(Path(args.quiz).read_text(encoding="utf-8-sig"))
    payload = SimpleNamespace(questions=[SimpleNamespace(**q) for q in data["questions"]])
    if args.mock:
        report = assess_mock(payload, args.count)
    else:
        if not args.source:
            parser.error("--source is required for academic evaluation")
        from dotenv import load_dotenv
        load_dotenv()
        source = Path(args.source).read_text(encoding="utf-8-sig")
        try:
            blocks, blueprint, judge = prepare_quality(source, args.count, args.difficulty, args.focus, args.prompt, "real")
            report = assess_quiz(payload, blocks, blueprint, judge)
        except (ValueError, JudgeError) as exc:
            report = QualityReport("needs_review", messages=[str(exc)])
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Status: {report.status}; score: {report.score}; report: {out}")
    return 0 if report.passed or report.status == "not_assessed" else 2


if __name__ == "__main__":
    raise SystemExit(main())
