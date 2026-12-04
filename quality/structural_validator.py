"""Structural quality checks before a generated quiz is persisted.

Works with the existing QuizPayload / QuizQuestion Pydantic models without
mutating them. It cannot verify factual or mathematical correctness.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class ValidationIssue:
    code: str
    message: str
    question_number: int | None = None


@dataclass
class ValidationResult:
    issues: list[ValidationIssue] = field(default_factory=list)

    @property
    def valid(self) -> bool:
        return not self.issues


def _normalize_text(value: str) -> str:
    """Ignore case and repeated whitespace when detecting exact duplicates."""
    return " ".join(value.casefold().split())


def _normalize_option(value: str) -> str:
    """Treat 'A. text' and 'B) TEXT' as the same answer text."""
    stripped = re.sub(r"^\s*[A-Da-d]\s*[.)\-:]\s*", "", value)
    return _normalize_text(stripped)


def validate_quiz(payload: Any, expected_count: int | None = None) -> ValidationResult:
    """Return all structural problems in a QuizPayload-like object.

    This is intentionally independent of database/API/LLM calls. Run it
    against a *final assembled* quiz, after question IDs are renumbered.
    """
    issues: list[ValidationIssue] = []
    questions = getattr(payload, "questions", None)

    if not isinstance(questions, list) or not questions:
        return ValidationResult([
            ValidationIssue("empty_quiz", "Bộ Quiz không có câu hỏi.")
        ])

    if expected_count is not None and len(questions) != expected_count:
        issues.append(ValidationIssue(
            "wrong_count",
            f"Yêu cầu {expected_count} câu nhưng nhận {len(questions)} câu."
        ))

    seen_questions: dict[str, int] = {}
    for number, question in enumerate(questions, start=1):
        question_id = getattr(question, "id", None)
        if question_id != number:
            issues.append(ValidationIssue(
                "invalid_order", f"ID cần là {number}, thực tế là {question_id}.", number
            ))

        stem = getattr(question, "question", None)
        if not isinstance(stem, str) or not stem.strip():
            issues.append(ValidationIssue(
                "empty_question", "Nội dung câu hỏi rỗng.", number
            ))
        else:
            normalized = _normalize_text(stem)
            if normalized in seen_questions:
                issues.append(ValidationIssue(
                    "duplicate_question",
                    f"Trùng nội dung với câu {seen_questions[normalized]}.", number
                ))
            else:
                seen_questions[normalized] = number

        options = getattr(question, "options", None)
        if not isinstance(options, list) or len(options) != 4:
            issues.append(ValidationIssue(
                "invalid_options", "Phải có đúng 4 lựa chọn.", number
            ))
        else:
            normalized_options: list[str] = []
            for index, option in enumerate(options):
                if not isinstance(option, str) or not _normalize_option(option):
                    issues.append(ValidationIssue(
                        "empty_option", f"Lựa chọn {'ABCD'[index]} rỗng.", number
                    ))
                else:
                    normalized_options.append(_normalize_option(option))
            if len(normalized_options) != len(set(normalized_options)):
                issues.append(ValidationIssue(
                    "duplicate_options", "Các lựa chọn có nội dung trùng nhau.", number
                ))

        if getattr(question, "correct_answer", None) not in ("A", "B", "C", "D"):
            issues.append(ValidationIssue(
                "invalid_answer", "Đáp án đúng phải thuộc A, B, C, D.", number
            ))

        explanation = getattr(question, "explanation", None)
        if not isinstance(explanation, str) or not explanation.strip():
            issues.append(ValidationIssue(
                "empty_explanation", "Thiếu lời giải thích.", number
            ))

    return ValidationResult(issues)
