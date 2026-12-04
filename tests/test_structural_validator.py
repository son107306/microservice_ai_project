"""Run with: python -m unittest discover -s tests -p 'test_structural_validator.py' -v"""

import unittest
from types import SimpleNamespace

from quality.structural_validator import validate_quiz


def make_question(number=1, question="Tính 2 + 2?", options=None,
                  answer="B", explanation="2 + 2 bằng 4."):
    return SimpleNamespace(
        id=number,
        question=question,
        options=options if options is not None else ["A. 3", "B. 4", "C. 5", "D. 6"],
        correct_answer=answer,
        explanation=explanation,
    )


class StructuralValidatorTests(unittest.TestCase):
    def test_valid_quiz(self):
        payload = SimpleNamespace(questions=[make_question()])
        self.assertTrue(validate_quiz(payload, expected_count=1).valid)

    def test_duplicate_option_ignoring_labels_and_case(self):
        question = make_question(options=["A. Hà Nội", "B) hà  nội", "C. Đà Nẵng", "D. Huế"])
        result = validate_quiz(SimpleNamespace(questions=[question]))
        self.assertIn("duplicate_options", {issue.code for issue in result.issues})

    def test_question_only_spaces(self):
        question = make_question(question="  \t  ")
        result = validate_quiz(SimpleNamespace(questions=[question]))
        self.assertIn("empty_question", {issue.code for issue in result.issues})

    def test_repeated_question(self):
        questions = [make_question(1), make_question(2, question=" TÍNH   2 + 2? ")]
        result = validate_quiz(SimpleNamespace(questions=questions))
        self.assertIn("duplicate_question", {issue.code for issue in result.issues})

    def test_incorrect_answer_and_missing_explanation(self):
        question = make_question(answer="E", explanation="  ")
        result = validate_quiz(SimpleNamespace(questions=[question]))
        self.assertEqual(
            {"invalid_answer", "empty_explanation"},
            {issue.code for issue in result.issues},
        )

    def test_wrong_question_count_and_order(self):
        payload = SimpleNamespace(questions=[make_question(number=3)])
        result = validate_quiz(payload, expected_count=2)
        self.assertIn("wrong_count", {issue.code for issue in result.issues})
        self.assertIn("invalid_order", {issue.code for issue in result.issues})

    def test_empty_quiz(self):
        result = validate_quiz(SimpleNamespace(questions=[]))
        self.assertIn("empty_quiz", {issue.code for issue in result.issues})

    def test_empty_option_after_letter_prefix(self):
        question = make_question(options=["A.", "B. 4", "C. 5", "D. 6"])
        result = validate_quiz(SimpleNamespace(questions=[question]))
        self.assertIn("empty_option", {issue.code for issue in result.issues})


if __name__ == "__main__":
    unittest.main()
