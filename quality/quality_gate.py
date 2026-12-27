"""Quality gate: validate, score, reject/repair, and audit without touching the DB."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from dataclasses import dataclass, asdict, field
from collections import Counter

from .structural_validator import validate_quiz
from .math_validator import validate_math
from .difficulty_evaluator import difficulty_rating, difficulty_satisfied
from .llm_evaluator import JudgeError, judge_concurrency
from .batch_evaluator import iter_assessments
from .quiz_evaluator import assess_duplicates, evaluate_quiz
from .rubric import (VERSION, QUESTION_WEIGHTS, QUIZ_WEIGHTS, PASS_SCORE, REVIEW_SCORE,
                     MIN_COVERAGE, REQUIRED_SCORE, weighted_score)


@dataclass
class QualityReport:
    status: str
    score: float | None = None
    rubric_version: str = VERSION
    criterion_points: dict = field(default_factory=dict)
    question_reports: list = field(default_factory=list)
    quiz_metrics: dict = field(default_factory=dict)
    structural_issues: list = field(default_factory=list)
    repair_ids: list = field(default_factory=list)
    messages: list = field(default_factory=list)
    blueprint: dict = field(default_factory=dict)
    assessment_stats: dict = field(default_factory=lambda: {"fresh_items": 0, "reused_items": 0})

    @property
    def passed(self):
        return self.status == "passed"

    def to_dict(self):
        return asdict(self)


def assess_quiz(payload, blocks, blueprint, judge, *, _memo=None):
    report = QualityReport("needs_review", blueprint=asdict(blueprint))
    structure = validate_quiz(payload, blueprint.count)
    if not structure.valid:
        report.status = "repair_required"
        report.structural_issues = [asdict(issue) for issue in structure.issues]
        report.repair_ids = sorted({issue.question_number for issue in structure.issues if issue.question_number is not None})
        report.messages.append("Cấu trúc chưa đạt; không gọi giám khảo cho dữ liệu lỗi.")
        return report
    issues = set()
    uncertain = False
    overlap_duplicates = len(payload.questions) > 1 and judge_concurrency(judge) > 1
    try:
        dup_pool = ThreadPoolExecutor(max_workers=1) if overlap_duplicates else None
        dup_future = dup_pool.submit(assess_duplicates, payload, blueprint, judge) if dup_pool else None
        try:
            for i, question, item in iter_assessments(payload, blocks, blueprint, judge, memo=_memo, stats=report.assessment_stats):
                expected = blueprint.expected_difficulties[i-1]
                math = validate_math(question)
                reasons = []
                ratings = dict(item["scores"])
                verdicts = item["option_verdicts"]
                true_options = ["ABCD"[j] for j, x in enumerate(verdicts) if x == "true"]
                confirmed = (item["answer_status"] == "correct" and item["independent_answer"] == question.correct_answer
                             and true_options == [question.correct_answer] and "unknown" not in verdicts)
                if math.status == "failed":
                    confirmed = False
                    reasons.append(math.reason)
                if not confirmed:
                    reasons.append("Đáp án chưa được xác nhận độc lập hoặc có lựa chọn đúng khác.")
                    if item["answer_status"] == "unknown" or "unknown" in verdicts:
                        uncertain = True
                ratings["correctness"] = 4 if confirmed else 0
                if item["source_status"] != "supported" or not item["evidence_verified"]:
                    ratings["faithfulness"] = 0
                    reasons.append("Chưa có căn cứ nguồn được xác minh.")
                    if item["source_status"] == "unknown" or not item["evidence_verified"]:
                        uncertain = True
                ratings["difficulty"] = difficulty_rating(expected, item["difficulty"])
                if difficulty_satisfied(expected, item["difficulty"], item["bloom_level"]):
                    if ratings["difficulty"] < 4:
                        ratings["difficulty"] = REQUIRED_SCORE
                else:
                    reasons.append(f"Độ khó yêu cầu {expected}, đánh giá {item['difficulty']}.")
                if item["difficulty"] == "unknown" or item["bloom_level"] == "unknown":
                    uncertain = True
                    reasons.append("Chưa phân loại được yêu cầu tư duy.")
                if item["topic_id"] is None:
                    ratings["relevance"] = 0
                    reasons.append("Không thuộc chủ đề trong ma trận.")
                for key in ("faithfulness", "relevance", "clarity", "explanation", "distractor_quality", "instruction_following"):
                    if ratings[key] < REQUIRED_SCORE:
                        reasons.append(f"{key}: {ratings[key]}/4, dưới mức yêu cầu {REQUIRED_SCORE}.")
                if reasons:
                    issues.add(i)
                    if _memo is not None:
                        _memo.pop(i, None)
                report.question_reports.append({"id": i, "topic_id": item["topic_id"], "expected_difficulty": expected,
                    "actual_difficulty": item["difficulty"], "bloom_level": item["bloom_level"],
                    "ratings": ratings, "weighted_points": round(weighted_score(ratings, QUESTION_WEIGHTS), 3),
                    "math": asdict(math), "judge": item, "issues": reasons})
            duplicate_pairs = dup_future.result() if dup_future is not None else None
            report.quiz_metrics = evaluate_quiz(
                payload, report.question_reports, blueprint, judge, duplicate_pairs=duplicate_pairs
            )
        finally:
            if dup_pool is not None:
                dup_pool.shutdown(wait=True)
    except JudgeError as exc:
        report.messages.append(str(exc))
        report.messages.append("Không đủ dữ liệu đánh giá; không công bố Quiz như đã kiểm định.")
        return report
    metrics = report.quiz_metrics
    for pair in metrics["duplicate_pairs"]:
        issues.add(pair["second"])
    all_topics_present = all(metrics["actual_topic_counts"].get(t.id, 0) > 0 for t in blueprint.topics)
    if metrics["coverage_ratio"] < MIN_COVERAGE or not all_topics_present:
        report.messages.append("Độ bao phủ dưới 80% hoặc thiếu một chủ đề trong ma trận.")
        surplus = Counter(metrics["actual_topic_counts"])
        for item in reversed(report.question_reports):
            topic = item["topic_id"]
            if topic is None or surplus[topic] > metrics["target_topic_counts"].get(topic, 0):
                issues.add(item["id"])
                if topic is not None:
                    surplus[topic] -= 1
    for key, weight in QUESTION_WEIGHTS.items():
        report.criterion_points[key] = weight * sum(q["ratings"][key] for q in report.question_reports) / (4 * blueprint.count)
    report.criterion_points["coverage"] = QUIZ_WEIGHTS["coverage"] * metrics["coverage_ratio"]
    report.criterion_points["diversity"] = QUIZ_WEIGHTS["diversity"] * metrics["diversity_ratio"]
    report.score = round(sum(report.criterion_points.values()), 2)
    report.criterion_points = {k: round(v, 2) for k, v in report.criterion_points.items()}
    if report.score >= PASS_SCORE and not issues and not uncertain and metrics["coverage_ratio"] >= MIN_COVERAGE and all_topics_present:
        report.status = "passed"
    else:
        report.status = "needs_review" if uncertain else "repair_required" if report.score >= REVIEW_SCORE else "rejected"
        if not issues and report.score < PASS_SCORE:
            issues.add(min(report.question_reports, key=lambda q: q["weighted_points"])["id"])
        report.messages.append("Chưa đạt điều kiện công bố; điểm tổng không ghi đè lỗi từng câu.")
    report.repair_ids = sorted(issues)
    return report


def assess_mock(payload, expected_count):
    structure = validate_quiz(payload, expected_count)
    return QualityReport("not_assessed" if structure.valid else "repair_required",
                         structural_issues=[asdict(i) for i in structure.issues],
                         messages=["Mock chỉ dùng kiểm thử hạ tầng, không được chứng nhận chất lượng học thuật."])


def _target_topics(report, blueprint, repair_ids):
    # Reallocate removed items to the most underrepresented target topics.
    remaining = Counter(q["topic_id"] for q in report.question_reports if q["id"] not in repair_ids)
    result = {}
    for index in repair_ids:
        topic = max(blueprint.topics, key=lambda t: t.target - remaining[t.id])
        result[index] = topic
        remaining[topic.id] += 1
    return result


def assess_and_repair(payload, blocks, blueprint, judge, repair=None, max_rounds=2):
    """repair(old_question, topic, expected_difficulty, feedback) -> compatible question.
    Returns an independent payload and all reports. Never silently accepts an exhausted job.
    """
    if type(max_rounds) is not int or not 0 <= max_rounds <= 2:
        raise ValueError("max_rounds must be 0..2")
    current = deepcopy(payload)
    history = []
    blocks = list(blocks)
    memo = {}  # Never shared across jobs or persisted.
    for round_index in range(max_rounds + 1):
        report = assess_quiz(current, blocks, blueprint, judge, _memo=memo)
        history.append(report)
        if report.passed or repair is None or round_index == max_rounds or not report.repair_ids:
            break
        if len(current.questions) != blueprint.count:
            break  # count error needs regeneration of the whole draft
        # Even a locally valid item may require repair for coverage/duplication.
        # Always reassess requested replacements, even if regeneration returns identical text.
        for index in report.repair_ids:
            memo.pop(index, None)
        targets = _target_topics(report, blueprint, report.repair_ids)
        item_by_id = {q["id"]: q for q in report.question_reports}
        replacements = {}
        try:
            repair_tasks = []
            for index in report.repair_ids:
                item = item_by_id.get(index, {})
                feedback = list(item.get("issues", [])) + [i["message"] for i in report.structural_issues if i["question_number"] == index]
                feedback += [p["reason"] for p in report.quiz_metrics.get("duplicate_pairs", []) if p["second"] == index]
                judge_reason = ((item.get("judge") or {}).get("reason") or "").strip()
                if judge_reason:
                    feedback.append("Nhận xét giám khảo: " + judge_reason[:280])
                feedback += report.messages
                repair_tasks.append((index, current.questions[index-1], targets[index], blueprint.expected_difficulties[index-1], feedback))
            workers = min(judge_concurrency(judge), len(repair_tasks))
            if workers > 1:
                with ThreadPoolExecutor(max_workers=workers) as pool:
                    futures = [
                        (index, pool.submit(repair, old_q, target_topic, expected_diff, feedback))
                        for index, old_q, target_topic, expected_diff, feedback in repair_tasks
                    ]
                    for index, future in futures:
                        replacements[index] = future.result()
            else:
                for index, old_q, target_topic, expected_diff, feedback in repair_tasks:
                    replacements[index] = repair(old_q, target_topic, expected_diff, feedback)
            updated = deepcopy(current)
            for index, question in replacements.items():
                updated.questions[index-1] = question
            for i, q in enumerate(updated.questions, 1):
                q.id = i
            current = updated
        except Exception as exc:
            report.messages.append(f"Sinh lại không hoàn tất ({type(exc).__name__}); không chấp nhận bản nháp.")
            break
    return current, history
