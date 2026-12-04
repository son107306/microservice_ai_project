import unittest
from types import SimpleNamespace as NS
from copy import deepcopy

from quality.source_validator import make_blocks, retrieve, evidence_exists
from quality.difficulty_evaluator import difficulty_plan, difficulty_rating
from quality.math_validator import validate_math
from quality.quiz_blueprint import create_blueprint
from quality.quality_gate import assess_quiz, assess_and_repair, assess_mock
from quality.llm_evaluator import JudgeError
from quality.rubric import weighted_score, QUESTION_WEIGHTS
from quality.worker_bridge import prepare_quality, check_quality

SOURCE = "Phép cộng và phép nhân số nguyên tuân theo thứ tự thực hiện phép tính. Định thức ma trận vuông có thể tính bằng khai triển theo hàng."
QUOTE1 = "Phép cộng và phép nhân số nguyên tuân theo thứ tự thực hiện phép tính."
QUOTE2 = "Định thức ma trận vuông có thể tính bằng khai triển theo hàng."


def question(i=1, determinant=False, wrong=False):
    if determinant:
        return NS(id=i, question="Tính định thức của ma trận A = [[2,0,1],[-1,3,4],[0,2,-1]]?",
                  options=["-24", "-5", "1", "5"], correct_answer="C" if wrong else "A",
                  explanation="Khai triển theo hàng đầu: -22 - 2 = -24.")
    return NS(id=i, question="Tính 2 + 3 * 4?", options=["11", "14", "20", "9"], correct_answer="B",
              explanation="Nhân trước, cộng sau: 2 + 12 = 14.")


def payload(*questions):
    return NS(questions=list(questions))


class FakeJudge:
    """Fixture only: deterministic outputs, not a real evaluation model."""
    def __init__(self, **overrides):
        self.overrides = overrides
        self.calls = 0

    def __call__(self, instruction, data):
        self.calls += 1
        if "Design a blueprint" in instruction:
            if data["question_count"] == 1:
                return {"supported": True, "topics": [{"name": "Số học", "target": 1, "block_id": "S1", "quote": QUOTE1}]}
            return {"supported": True, "topics": [
                {"name": "Số học", "target": 1, "block_id": "S1", "quote": QUOTE1},
                {"name": "Định thức", "target": data["question_count"]-1, "block_id": "S1", "quote": QUOTE2}]}
        if "Inspect the quiz" in instruction:
            return {"duplicate_pairs": self.overrides.get("duplicate_pairs", [])}
        q = data["question"]
        det = "định thức" in q["question"]
        key = "A" if det else "B"
        if self.overrides.get("trust_wrong_key"):
            key = q["correct_answer"]
        topic = "T2" if det and len(data["topics"]) > 1 else "T1"
        out = {"answer_status": "correct" if key == q["correct_answer"] else "incorrect",
               "independent_answer": key, "option_verdicts": ["true" if k == key else "false" for k in "ABCD"],
               "source_status": "supported", "block_id": "S1", "quote": QUOTE2 if det else QUOTE1,
               "topic_id": topic, "difficulty": data["expected_difficulty"], "bloom_level": "apply",
               "scores": {k: 4 for k in ("faithfulness", "relevance", "clarity", "explanation", "distractor_quality", "instruction_following")},
               "reason": "Fixture for isolated testing."}
        for k, v in self.overrides.items():
            if k in out:
                out[k] = v
        return out


class QualityTests(unittest.TestCase):
    def setUp(self):
        self.blocks = make_blocks(SOURCE)
        self.judge = FakeJudge()
        self.plan = create_blueprint(self.blocks, 2, "medium", "", "", self.judge)
        self.valid = payload(question(), question(2, determinant=True))

    def test_progressive_matches_adapter(self):
        self.assertEqual(difficulty_plan(5, "progressive"), ["easy", "easy", "medium", "hard", "hard"])
        self.assertEqual(difficulty_rating("hard", "easy"), 0)
        self.assertEqual(difficulty_rating("hard", "medium"), 2)

    def test_weighted_maximum(self):
        self.assertEqual(weighted_score({k:4 for k in QUESTION_WEIGHTS}, QUESTION_WEIGHTS), 85)
        with self.assertRaises(ValueError):
            weighted_score({}, QUESTION_WEIGHTS)

    def test_evidence_exact_and_case_sensitive(self):
        self.assertTrue(evidence_exists(self.blocks, "S1", QUOTE1))
        self.assertFalse(evidence_exists(self.blocks, "S1", QUOTE1.upper()))
        self.assertFalse(evidence_exists(self.blocks, "S9", QUOTE1))
        self.assertFalse(evidence_exists(self.blocks, "S1", "nguồn bịa đặt không tồn tại"))

    def test_source_retrieval_and_limit(self):
        blocks = make_blocks("alpha beta gamma delta "*300 + "định thức ma trận "*300, size=500, overlap=50)
        self.assertIn("định thức", retrieve(blocks, "định thức ma trận", 1)[0].text)
        with self.assertRaises(ValueError):
            make_blocks("x"*120001)

    def test_arithmetic(self):
        self.assertEqual(validate_math(question()).status, "verified")
        self.assertEqual(validate_math(question()).expected, "14")

    def test_determinant_groq_counterexample(self):
        q = question(determinant=True, wrong=True)
        q.options = ["-5", "-1", "1", "5"]
        result = validate_math(q)
        self.assertEqual(result.status, "failed")
        self.assertEqual(result.expected, "-24")

    def test_two_equivalent_math_options(self):
        q = question()
        q.options = ["14/1", "14", "20", "9"]
        self.assertEqual(validate_math(q).status, "failed")

    def test_unsupported_math_not_checked(self):
        q = question()
        q.question = "Chứng minh định lý sau?"
        self.assertEqual(validate_math(q).status, "not_checked")
        q.question = "Tính 2 ** 10000000?"
        self.assertEqual(validate_math(q).status, "not_checked")

    def test_blueprint_invalid_counts(self):
        def bad(*args):
            return {"supported":True,"topics":[{"name":"Số học", "target":3, "block_id":"S1", "quote":QUOTE1}]}
        with self.assertRaises(JudgeError):
            create_blueprint(self.blocks, 2, "medium", "", "", bad)

    def test_blueprint_unsupported_focus(self):
        with self.assertRaises(JudgeError):
            create_blueprint(self.blocks, 2, "medium", "BFS", "", lambda *args: {"supported":False})

    def test_pass_with_fixture(self):
        r = assess_quiz(self.valid, self.blocks, self.plan, self.judge)
        self.assertTrue(r.passed)
        self.assertEqual(r.score, 100)
        self.assertEqual(r.quiz_metrics["coverage_ratio"], 1)

    def test_structure_blocks_judge_calls(self):
        before = self.judge.calls
        self.valid.questions[0].options[0] = "14"
        r = assess_quiz(self.valid, self.blocks, self.plan, self.judge)
        self.assertFalse(r.passed)
        self.assertEqual(before, self.judge.calls)
        self.assertEqual(r.repair_ids, [1])

    def test_math_overrides_agreeing_judge(self):
        self.valid.questions[1].correct_answer = "C"
        r = assess_quiz(self.valid, self.blocks, self.plan, FakeJudge(trust_wrong_key=True))
        self.assertFalse(r.passed)
        self.assertIn(2, r.repair_ids)
        self.assertEqual(r.question_reports[1]["ratings"]["correctness"], 0)

    def test_wrong_difficulty_blocks_pass(self):
        r = assess_quiz(self.valid, self.blocks, self.plan, FakeJudge(difficulty="easy"))
        self.assertFalse(r.passed)
        self.assertEqual(r.repair_ids, [1,2])

    def test_fabricated_evidence(self):
        r = assess_quiz(self.valid, self.blocks, self.plan, FakeJudge(quote="Không hề xuất hiện trong nguồn."))
        self.assertEqual(r.status, "needs_review")
        self.assertFalse(r.passed)

    def test_missing_topic_coverage(self):
        r = assess_quiz(self.valid, self.blocks, self.plan, FakeJudge(topic_id="T1"))
        self.assertFalse(r.passed)
        self.assertEqual(r.quiz_metrics["coverage_ratio"], 0.5)
        self.assertEqual(r.quiz_metrics["missing_topic_counts"], {"T2": 1})

    def test_semantic_duplicates(self):
        r = assess_quiz(self.valid, self.blocks, self.plan, FakeJudge(duplicate_pairs=[{"first":1,"second":2,"reason":"Fixture duplicate"}]))
        self.assertFalse(r.passed)
        self.assertIn(2, r.repair_ids)

    def test_unknown_answer(self):
        r = assess_quiz(self.valid, self.blocks, self.plan, FakeJudge(answer_status="unknown", option_verdicts=["unknown"]*4))
        self.assertEqual(r.status, "needs_review")

    def test_malformed_judge_output(self):
        r = assess_quiz(self.valid, self.blocks, self.plan, FakeJudge(scores={"relevance":4}))
        self.assertEqual(r.status, "needs_review")
        self.assertIsNone(r.score)

    def test_judge_failure(self):
        def failed(*args): raise JudgeError("Judge HTTP 503")
        r = assess_quiz(self.valid, self.blocks, self.plan, failed)
        self.assertFalse(r.passed)
        self.assertIsNone(r.score)

    def test_relevance_minimum_prevents_high_score_pass(self):
        scores = {k:4 for k in ("faithfulness", "relevance", "clarity", "explanation", "distractor_quality", "instruction_following")}
        scores["relevance"] = 2
        r = assess_quiz(self.valid, self.blocks, self.plan, FakeJudge(scores=scores))
        self.assertGreaterEqual(r.score, 85)
        self.assertFalse(r.passed)

    def test_repair_only_failed_question(self):
        self.valid.questions[1].correct_answer = "C"
        def repair(old, topic, difficulty, feedback):
            self.assertEqual(old.id, 2)
            self.assertEqual(topic.id, "T2")
            self.assertTrue(feedback)
            return question(2, determinant=True)
        new, reports = assess_and_repair(self.valid, self.blocks, self.plan, self.judge, repair)
        self.assertEqual(len(reports), 2)
        self.assertTrue(reports[-1].passed)
        self.assertEqual(new.questions[1].correct_answer, "A")
        self.assertEqual(self.valid.questions[1].correct_answer, "C")

    def test_repair_exhaustion(self):
        self.valid.questions[1].correct_answer = "C"
        _, reports = assess_and_repair(self.valid, self.blocks, self.plan, self.judge,
                                       lambda old, *_: deepcopy(old), max_rounds=2)
        self.assertEqual(len(reports), 3)
        self.assertFalse(reports[-1].passed)

    def test_mock_never_academic_pass(self):
        r = assess_mock(self.valid, 2)
        self.assertEqual(r.status, "not_assessed")
        self.assertFalse(r.passed)
        self.assertIsNone(r.score)
        ctx = prepare_quality("", 2, "medium", "", "", "mock")
        _, reports = check_quality(self.valid, 2, "mock", ctx, None)
        self.assertEqual(reports[0].status, "not_assessed")


if __name__ == "__main__":
    unittest.main()
