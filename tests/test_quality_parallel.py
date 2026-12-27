"""Verify parallel quality-gate execution preserves exact ordering and fail-closed rules."""
import os
import threading
import time
import unittest
from unittest.mock import patch

from quality.batch_evaluator import iter_assessments
from quality.llm_evaluator import (
    BATCH_PROMPT,
    ITEM_PROMPT,
    JsonJudge,
    JudgeError,
    judge_concurrency,
)
from quality.quality_gate import assess_and_repair, assess_quiz
from quality.quiz_blueprint import create_blueprint
from quality.quiz_evaluator import DUPLICATE_PROMPT
from quality.source_validator import make_blocks
from tests.test_quality_week7 import SOURCE, FakeJudge, payload, question


class ParallelQualityTests(unittest.TestCase):
    def setUp(self):
        self.blocks = make_blocks(SOURCE)
        self.judge = JsonJudge(
            "anthropic",
            "deepseek-v4.1-flash-1017",
            "dummy-key",
            "https://1gw.gwai.cloud/v1",
        )

    def test_concurrency_defaults_by_provider(self):
        gemini = JsonJudge("gemini", "gemini-2.5-flash", "dummy")
        deepseek = JsonJudge(
            "openai_compatible",
            "deepseek-chat",
            "dummy",
            "https://api.deepseek.com/v1",
        )
        with patch.dict("os.environ", {}, clear=False):
            os.environ.pop("QUALITY_MAX_CONCURRENCY", None)
            self.assertEqual(judge_concurrency(self.judge), 3)
            self.assertEqual(judge_concurrency(deepseek), 3)
            self.assertEqual(judge_concurrency(gemini), 1)
            self.assertEqual(judge_concurrency(FakeJudge()), 1)

    def test_anthropic_defaults_batch_size_5(self):
        plan = create_blueprint(self.blocks, 5, "medium", "", "", FakeJudge())
        quiz = payload(
            question(1),
            question(2, determinant=True),
            question(3),
            question(4, determinant=True),
            question(5),
        )
        seen_batch_sizes = []

        def fake(instruction, data):
            if instruction.startswith(BATCH_PROMPT):
                seen_batch_sizes.append(len(data["items"]))
                return {
                    "assessments": [
                        {
                            "id": row["id"],
                            "assessment": FakeJudge()(
                                ITEM_PROMPT, {**row, "topics": data["topics"]}
                            ),
                        }
                        for row in data["items"]
                    ]
                }
            return FakeJudge()(instruction, data)

        with patch.dict("os.environ", {}, clear=False):
            os.environ.pop("QUALITY_BATCH_SIZE", None)
            with patch.object(JsonJudge, "__call__", side_effect=fake):
                results = list(iter_assessments(quiz, self.blocks, plan, self.judge))
        self.assertEqual(seen_batch_sizes, [5])
        self.assertEqual([r[0] for r in results], [1, 2, 3, 4, 5])

    def test_parallel_batches_and_duplicate_overlap_preserve_order(self):
        plan = create_blueprint(self.blocks, 4, "medium", "", "", FakeJudge())
        q3 = question(3, determinant=True)
        q3.question = "Xác định định thức của ma trận A = [[2,0,1],[-1,3,4],[0,2,-1]]?"
        q4 = question(4, determinant=True)
        q4.question = "Tìm giá trị định thức của ma trận A = [[2,0,1],[-1,3,4],[0,2,-1]]?"
        quiz = payload(question(1), question(2, determinant=True), q3, q4)
        lock = threading.Lock()
        active = 0
        max_active = 0

        def slow_fake(instruction, data):
            nonlocal active, max_active
            with lock:
                active += 1
                max_active = max(max_active, active)
            try:
                time.sleep(0.06)
                if instruction.startswith(BATCH_PROMPT):
                    return {
                        "assessments": [
                            {
                                "id": row["id"],
                                "assessment": FakeJudge()(
                                    ITEM_PROMPT, {**row, "topics": data["topics"]}
                                ),
                            }
                            for row in reversed(data["items"])
                        ]
                    }
                return FakeJudge()(instruction, data)
            finally:
                with lock:
                    active -= 1

        with patch.dict(
            "os.environ", {"QUALITY_BATCH_SIZE": "2", "QUALITY_MAX_CONCURRENCY": "3"}
        ), patch.object(JsonJudge, "__call__", side_effect=slow_fake):
            report = assess_quiz(quiz, self.blocks, plan, self.judge)

        self.assertTrue(report.passed)
        self.assertEqual(report.score, 100)
        self.assertEqual([q["id"] for q in report.question_reports], [1, 2, 3, 4])
        self.assertGreaterEqual(max_active, 2)

    def test_parallel_repair_preserves_order_and_passes(self):
        plan = create_blueprint(self.blocks, 2, "medium", "", "", FakeJudge())
        quiz = payload(question(1), question(2, determinant=True))
        quiz.questions[0].correct_answer = "C"
        quiz.questions[1].correct_answer = "C"

        lock = threading.Lock()
        active = 0
        max_active = 0

        def fake_judge(instruction, data):
            if instruction.startswith(BATCH_PROMPT):
                return {
                    "assessments": [
                        {
                            "id": row["id"],
                            "assessment": FakeJudge()(
                                ITEM_PROMPT, {**row, "topics": data["topics"]}
                            ),
                        }
                        for row in data["items"]
                    ]
                }
            return FakeJudge()(instruction, data)

        def parallel_repair(old_q, topic, expected_diff, feedback):
            nonlocal active, max_active
            with lock:
                active += 1
                max_active = max(max_active, active)
            try:
                time.sleep(0.06)
                return question(old_q.id, determinant=(old_q.id == 2))
            finally:
                with lock:
                    active -= 1

        with patch.dict(
            "os.environ", {"QUALITY_BATCH_SIZE": "5", "QUALITY_MAX_CONCURRENCY": "3"}
        ), patch.object(JsonJudge, "__call__", side_effect=fake_judge):
            repaired, reports = assess_and_repair(
                quiz, self.blocks, plan, self.judge, parallel_repair
            )

        self.assertTrue(reports[-1].passed)
        self.assertEqual([q.id for q in repaired.questions], [1, 2])
        self.assertEqual(repaired.questions[0].correct_answer, "B")
        self.assertEqual(repaired.questions[1].correct_answer, "A")
        self.assertGreaterEqual(max_active, 2)

    def test_duplicate_error_still_fails_closed(self):
        plan = create_blueprint(self.blocks, 2, "medium", "", "", FakeJudge())
        quiz = payload(question(1), question(2, determinant=True))

        def fail_dup(instruction, data):
            if instruction == DUPLICATE_PROMPT:
                raise JudgeError("Judge HTTP 503")
            if instruction.startswith(BATCH_PROMPT):
                return {
                    "assessments": [
                        {
                            "id": row["id"],
                            "assessment": FakeJudge()(
                                ITEM_PROMPT, {**row, "topics": data["topics"]}
                            ),
                        }
                        for row in data["items"]
                    ]
                }
            return FakeJudge()(instruction, data)

        with patch.object(JsonJudge, "__call__", side_effect=fail_dup):
            report = assess_quiz(quiz, self.blocks, plan, self.judge)
        self.assertFalse(report.passed)
        self.assertEqual(report.status, "needs_review")
        self.assertIsNone(report.score)

    def test_restore_excerpt_id_single_and_multi_same_block_fail_closed(self):
        from quality.llm_evaluator import _restore_excerpt_quote

        evidence = {
            "E1": ("S1", "Đoạn trích một đầy đủ dữ kiện."),
            "E2": ("S1", "Đoạn trích hai đầy đủ dữ kiện."),
            "E3": ("S2", "Đoạn trích khác khối S2."),
        }
        single = {"source_status": "supported", "block_id": "S1", "quote": " E1 "}
        _restore_excerpt_quote(single, evidence)
        self.assertEqual(single["quote"], "Đoạn trích một đầy đủ dữ kiện.")

        multi_same = {"source_status": "supported", "block_id": "S1", "quote": "E1; E2"}
        _restore_excerpt_quote(multi_same, evidence)
        self.assertEqual(multi_same["quote"], "Đoạn trích một đầy đủ dữ kiện.")

        multi_cross = {"source_status": "supported", "block_id": "S1", "quote": "E1; E3"}
        _restore_excerpt_quote(multi_cross, evidence)
        self.assertEqual(multi_cross["quote"], "E1; E3")

        unknown = {"source_status": "supported", "block_id": "S1", "quote": "E99"}
        _restore_excerpt_quote(unknown, evidence)
        self.assertEqual(unknown["quote"], "E99")

    def test_hard_with_higher_order_bloom_reconciled_while_apply_still_fails(self):
        plan = create_blueprint(self.blocks, 2, "hard", "", "", FakeJudge())
        quiz = payload(question(1), question(2, determinant=True))

        # Judge certifies Bloom=analyze but labels medium: passes with rating=3 (score 97.5).
        r_analyze = assess_quiz(
            quiz, self.blocks, plan, FakeJudge(difficulty="medium", bloom_level="analyze")
        )
        self.assertTrue(r_analyze.passed)
        self.assertEqual(r_analyze.question_reports[0]["ratings"]["difficulty"], 3)
        self.assertEqual(r_analyze.score, 97.5)

        # Judge labels medium + Bloom=apply: genuinely not hard, must still fail closed.
        r_apply = assess_quiz(
            quiz, self.blocks, plan, FakeJudge(difficulty="medium", bloom_level="apply")
        )
        self.assertFalse(r_apply.passed)
        self.assertEqual(r_apply.repair_ids, [1, 2])

        # Judge labels easy + Bloom=analyze: 2 tiers off, must still fail closed.
        r_easy = assess_quiz(
            quiz, self.blocks, plan, FakeJudge(difficulty="easy", bloom_level="analyze")
        )
        self.assertFalse(r_easy.passed)

    def test_repair_receives_judge_reason_in_feedback(self):
        plan = create_blueprint(self.blocks, 2, "medium", "", "", FakeJudge())
        quiz = payload(question(1), question(2, determinant=True))
        quiz.questions[1].correct_answer = "C"
        captured = []

        def repair(old_q, topic, expected_diff, feedback):
            captured.extend(feedback)
            return question(2, determinant=True)

        _, reports = assess_and_repair(
            quiz, self.blocks, plan, FakeJudge(reason="Cần tách rõ điều kiện của đáp án đúng."), repair
        )
        self.assertTrue(reports[-1].passed)
        self.assertTrue(any("Nhận xét giám khảo:" in line for line in captured))


if __name__ == "__main__":
    unittest.main()
