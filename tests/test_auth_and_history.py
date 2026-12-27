"""Unit & regression tests for auth, ownership isolation, API safety, and worker idempotency."""
from io import BytesIO
import os
import tempfile
import unittest
import uuid
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from fastapi import HTTPException, UploadFile
from sqlalchemy.exc import IntegrityError

from shared.auth import (
    create_access_token,
    decode_access_token,
    get_current_user,
    get_optional_user,
    hash_password,
    normalize_email,
    validate_full_name,
    validate_password,
    verify_password,
)


def _import_core_service():
    temp_uploads = os.path.join(tempfile.gettempdir(), "quizgen_test_uploads")
    with patch.dict("os.environ", {"UPLOAD_DIR": temp_uploads}):
        import core_service.main as core_main
    return core_main


class AuthHelperTests(unittest.TestCase):
    def test_password_hash_and_verify(self):
        h1 = hash_password("secret123")
        h2 = hash_password("secret123")
        self.assertNotEqual(h1, h2)
        self.assertTrue(h1.startswith("pbkdf2_sha256$"))
        self.assertTrue(verify_password("secret123", h1))
        self.assertTrue(verify_password("secret123", h2))
        self.assertFalse(verify_password("wrong123", h1))
        self.assertFalse(verify_password("secret123", "not-a-valid-hash"))

    def test_input_validation(self):
        self.assertEqual(normalize_email("  Son.NV@HUST.edu.vn "), "son.nv@hust.edu.vn")
        with self.assertRaises(ValueError):
            normalize_email("not-an-email")
        self.assertEqual(validate_full_name("  Nguyễn   Văn Sơn "), "Nguyễn Văn Sơn")
        with self.assertRaises(ValueError):
            validate_full_name("A")
        with self.assertRaises(ValueError):
            validate_password("12345")

    def test_jwt_create_decode_tamper_and_expiry(self):
        uid = uuid.uuid4()
        with patch.dict("os.environ", {"AUTH_SECRET_KEY": "unit-test-secret-key"}):
            token = create_access_token(uid, "son@hust.edu.vn", "Nguyễn Văn Sơn", expires_seconds=60)
            payload = decode_access_token(token)
            self.assertEqual(payload["sub"], str(uid))
            self.assertEqual(payload["email"], "son@hust.edu.vn")
            self.assertEqual(payload["name"], "Nguyễn Văn Sơn")

            # Tampered signature fails closed.
            parts = token.split(".")
            tampered = f"{parts[0]}.{parts[1]}.{'A' * len(parts[2])}"
            with self.assertRaises(ValueError):
                decode_access_token(tampered)

            # Different secret fails closed.
            with patch.dict("os.environ", {"AUTH_SECRET_KEY": "different-secret"}):
                with self.assertRaises(ValueError):
                    decode_access_token(token)

            # Expired token fails closed.
            expired = create_access_token(uid, "son@hust.edu.vn", "Sơn", expires_seconds=-5)
            with self.assertRaises(ValueError):
                decode_access_token(expired)

    def test_optional_and_required_dependencies(self):
        self.assertIsNone(get_optional_user(authorization=None, db=None))
        with self.assertRaises(HTTPException) as ctx:
            get_optional_user(authorization="Basic abc", db=None)
        self.assertEqual(ctx.exception.status_code, 401)
        with self.assertRaises(HTTPException) as ctx2:
            get_current_user(user=None)
        self.assertEqual(ctx2.exception.status_code, 401)

    def test_sqlalchemy_mappers_configure_cleanly(self):
        from sqlalchemy.orm import configure_mappers
        from shared import models  # noqa: F401

        configure_mappers()


class _FakeQuery:
    def __init__(self, first_value=None):
        self._first_value = first_value

    def filter(self, *args, **kwargs):
        return self

    def order_by(self, *args, **kwargs):
        return self

    def first(self):
        return self._first_value

    def all(self):
        return [] if self._first_value is None else [self._first_value]


class _ModelRouterSession:
    def __init__(self, mapping):
        self._mapping = mapping
        self.added = []
        self.committed = 0
        self.rolled_back = 0

    def query(self, model):
        val = self._mapping.get(model)
        if isinstance(val, list):
            item = val.pop(0) if val else None
            return _FakeQuery(item)
        return _FakeQuery(val)

    def add(self, obj):
        if getattr(obj, "id", None) is None:
            obj.id = uuid.uuid4()
        self.added.append(obj)

    def flush(self):
        pass

    def commit(self):
        self.committed += 1

    def rollback(self):
        self.rolled_back += 1

    def refresh(self, obj):
        pass

    def delete(self, obj):
        pass

    def close(self):
        pass


class CoreAndJobSecurityTests(unittest.TestCase):
    def test_upload_rejects_filename_over_255_chars(self):
        core_main = _import_core_service()
        long_name = ("a" * 256) + ".pdf"
        upload = UploadFile(filename=long_name, file=BytesIO(b"%PDF-1.4 content"))
        db = _ModelRouterSession({})
        with self.assertRaises(HTTPException) as ctx:
            core_main.upload_document(file=upload, db=db, current_user=None)
        self.assertEqual(ctx.exception.status_code, 400)
        self.assertNotIn("INSERT INTO", str(ctx.exception.detail))

    def test_upload_unexpected_error_hides_sql_details(self):
        core_main = _import_core_service()
        upload = UploadFile(filename="sample.pdf", file=BytesIO(b"%PDF-1.4 content"))
        db = _ModelRouterSession({})
        db.commit = MagicMock(side_effect=RuntimeError("INSERT INTO documents VALUES ('secret')"))
        with tempfile.TemporaryDirectory() as tmpdir:
            with patch.object(core_main, "UPLOAD_DIR", tmpdir):
                with self.assertLogs("core_service.main", level="ERROR"):
                    with self.assertRaises(HTTPException) as ctx:
                        core_main.upload_document(file=upload, db=db, current_user=None)
                self.assertEqual(os.listdir(tmpdir), [])
        self.assertEqual(ctx.exception.status_code, 500)
        self.assertNotIn("INSERT INTO", str(ctx.exception.detail))
        self.assertNotIn("secret", str(ctx.exception.detail))

    def test_user_a_b_ownership_isolation(self):
        core_main = _import_core_service()
        import job_service.main as job_main
        from shared.models import Document, Job, Quiz

        user_a = SimpleNamespace(id=uuid.uuid4())
        user_b = SimpleNamespace(id=uuid.uuid4())
        doc_a = SimpleNamespace(
            id=uuid.uuid4(),
            user_id=user_a.id,
            filename="private.pdf",
            file_type=".pdf",
            file_size=1234,
        )
        job_a = SimpleNamespace(
            id=uuid.uuid4(),
            document_id=doc_a.id,
            user_id=user_a.id,
            status="processing",
            provider="mock",
            total_time_ms=0.0,
            error_message="",
            difficulty="progressive",
            focus_topics=None,
            custom_prompt=None,
        )
        quiz_a = SimpleNamespace(
            id=uuid.uuid4(),
            job_id=job_a.id,
            document_id=doc_a.id,
            user_id=user_a.id,
            topic_summary="Summary",
            question_count=5,
            created_at=None,
        )

        db = _ModelRouterSession({Document: doc_a, Job: job_a, Quiz: quiz_a})

        # User B and anonymous cannot access User A's document, job, or quiz.
        for intruder in (user_b, None):
            with self.assertRaises(HTTPException) as c1:
                core_main.get_document(str(doc_a.id), db=db, current_user=intruder)
            self.assertEqual(c1.exception.status_code, 403)

            with self.assertRaises(HTTPException) as c2:
                core_main.get_quiz_result(str(quiz_a.id), db=db, current_user=intruder)
            self.assertEqual(c2.exception.status_code, 403)

            with self.assertRaises(HTTPException) as c3:
                job_main.create_job(document_id=str(doc_a.id), db=db, current_user=intruder)
            self.assertEqual(c3.exception.status_code, 403)

            with self.assertRaises(HTTPException) as c4:
                job_main.get_job_status(str(job_a.id), db=db, current_user=intruder)
            self.assertEqual(c4.exception.status_code, 403)

        with self.assertRaises(HTTPException) as c5:
            core_main.delete_quiz(str(quiz_a.id), db=db, current_user=user_b)
        self.assertEqual(c5.exception.status_code, 403)

        # Owner (User A) succeeds.
        res_doc = core_main.get_document(str(doc_a.id), db=db, current_user=user_a)
        self.assertEqual(res_doc["document_id"], str(doc_a.id))
        res_job = job_main.get_job_status(str(job_a.id), db=db, current_user=user_a)
        self.assertEqual(res_job["job_id"], str(job_a.id))

    def test_create_job_enforces_server_model_and_hides_broker_error(self):
        import job_service.main as job_main
        from shared.models import Document

        doc = SimpleNamespace(id=uuid.uuid4(), user_id=None)
        db = _ModelRouterSession({Document: doc})
        with patch.dict("os.environ", {"DEEPSEEK_MODEL": "deepseek-v4.1-flash-1017"}):
            with patch.object(job_main.celery_app, "send_task") as mock_send:
                resp = job_main.create_job(
                    document_id=str(doc.id),
                    provider="deepseek",
                    model_name="client-spoofed-model",
                    question_count=5,
                    difficulty="progressive",
                    focus_topics=None,
                    custom_prompt=None,
                    db=db,
                    current_user=None,
                )
        mock_send.assert_called_once()
        self.assertEqual(resp["status"], "queued")
        self.assertEqual(db.added[0].model_name, "deepseek-v4.1-flash-1017")

        # RabbitMQ publish failure must not leak broker credentials into DB error_message.
        db2 = _ModelRouterSession({Document: doc})
        with patch.object(
            job_main.celery_app,
            "send_task",
            side_effect=RuntimeError("amqp://quiz_user:TOPSECRET@rabbitmq:5672// refused"),
        ):
            with self.assertLogs("job_service.main", level="ERROR"):
                with self.assertRaises(HTTPException) as ctx:
                    job_main.create_job(
                        document_id=str(doc.id),
                        provider="mock",
                        model_name=None,
                        question_count=5,
                        difficulty="progressive",
                        focus_topics=None,
                        custom_prompt=None,
                        db=db2,
                        current_user=None,
                    )
        self.assertEqual(ctx.exception.status_code, 503)
        self.assertNotIn("TOPSECRET", db2.added[0].error_message)
        self.assertNotIn("amqp://", db2.added[0].error_message)


class WorkerIdempotencyAndSafetyTests(unittest.TestCase):
    def test_concurrent_unique_job_id_race_returns_completed(self):
        import worker.tasks as worker_tasks
        from shared.models import Document, Job, Quiz

        job_id = uuid.uuid4()
        doc_id = uuid.uuid4()
        saved_quiz = SimpleNamespace(id=uuid.uuid4(), job_id=job_id)
        job = SimpleNamespace(
            id=job_id,
            document_id=doc_id,
            user_id=None,
            status="queued",
            provider="mock",
            model_name="mock-llm",
            question_count=1,
            difficulty="easy",
            focus_topics=None,
            custom_prompt=None,
            error_message=None,
            retry_count=0,
            llm_latency_ms=None,
            total_time_ms=None,
        )

        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
            tmp.write(b"fake")
            tmp_path = tmp.name

        try:
            doc = SimpleNamespace(id=doc_id, filename="sample.pdf", file_path=tmp_path, character_count=0)
            # First Quiz query returns None (race window); recovery query returns saved_quiz.
            db = _ModelRouterSession({Job: [job, job], Document: doc, Quiz: [None, saved_quiz]})
            commit_calls = {"count": 0}

            def racing_commit():
                commit_calls["count"] += 1
                # Commit 1 sets processing; commit 2 hits UNIQUE(job_id) from concurrent worker; commit 3 persists completed.
                if commit_calls["count"] == 2:
                    raise IntegrityError("INSERT INTO quizzes", {}, Exception("duplicate key"))

            db.commit = racing_commit

            mock_report = SimpleNamespace(status="not_assessed", passed=False)
            with (
                self.assertLogs("worker.tasks", level="ERROR"),
                patch.object(worker_tasks, "SessionLocal", return_value=db),
                patch.object(worker_tasks, "extract_document", return_value="Nội dung kiểm thử đầy đủ cho câu hỏi mẫu."),
                patch.object(worker_tasks, "prepare_quality", return_value=(None, None)),
                patch.object(worker_tasks, "check_quality", side_effect=lambda payload, *a: (payload, [mock_report])),
                patch.object(worker_tasks, "save_quality_reports"),
            ):
                result = worker_tasks.process_quiz_generation.run(str(job_id))

            self.assertEqual(result["status"], "completed")
            self.assertEqual(result["quiz_id"], str(saved_quiz.id))
            self.assertEqual(job.status, "completed")
            self.assertIsNone(job.error_message)
        finally:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)

    def test_worker_sanitizes_internal_errors_and_keeps_domain_errors(self):
        import worker.tasks as worker_tasks
        from quality.llm_evaluator import JudgeError
        from shared.models import Document, Job, Quiz

        # 1. Unexpected internal error must be sanitized.
        job_id = uuid.uuid4()
        job = SimpleNamespace(
            id=job_id,
            document_id=uuid.uuid4(),
            user_id=None,
            status="queued",
            provider="mock",
            model_name="mock-llm",
            question_count=5,
            difficulty="easy",
            focus_topics=None,
            custom_prompt=None,
            error_message=None,
            retry_count=0,
        )
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
            tmp.write(b"fake")
            tmp_path = tmp.name

        try:
            doc = SimpleNamespace(id=job.document_id, filename="doc.pdf", file_path=tmp_path, character_count=0)
            db = _ModelRouterSession({Job: [job, job], Document: doc, Quiz: [None, None]})
            with (
                self.assertLogs("worker.tasks", level="ERROR"),
                patch.object(worker_tasks, "SessionLocal", return_value=db),
                patch.object(worker_tasks, "extract_document", side_effect=RuntimeError("SQL INSERT INTO internal")),
            ):
                with self.assertRaises(RuntimeError):
                    worker_tasks.process_quiz_generation.run(str(job_id))
            self.assertEqual(job.status, "failed")
            self.assertNotIn("INSERT INTO", job.error_message)

            # 2. Domain JudgeError is preserved for clarity.
            job.status = "queued"
            job.retry_count = 0
            job.error_message = None
            db2 = _ModelRouterSession({Job: [job, job], Document: doc, Quiz: [None, None]})
            with (
                self.assertLogs("worker.tasks", level="ERROR"),
                patch.object(worker_tasks, "SessionLocal", return_value=db2),
                patch.object(worker_tasks, "extract_document", side_effect=JudgeError("Judge HTTP 429")),
            ):
                with self.assertRaises(JudgeError):
                    worker_tasks.process_quiz_generation.run(str(job_id))
            self.assertEqual(job.status, "failed")
            self.assertEqual(job.error_message, "Judge HTTP 429")

            # 3. JSONDecodeError and Pydantic ValidationError return friendly Vietnamese message.
            from json import JSONDecodeError
            from llm_adapter import QuizPayload
            from pydantic import ValidationError

            for exc_factory, expected_exc in (
                (lambda: JSONDecodeError("Expecting value", "{bad", 1), JSONDecodeError),
                (lambda: QuizPayload.model_validate({"questions": [{"id": 0}]}), ValidationError),
            ):
                job.status = "queued"
                job.retry_count = 0
                job.error_message = None
                db3 = _ModelRouterSession({Job: [job, job], Document: doc, Quiz: [None, None]})

                def _raise_exc(*_a, _factory=exc_factory, **_kw):
                    err = _factory()
                    if isinstance(err, Exception):
                        raise err

                with (
                    self.assertLogs("worker.tasks", level="ERROR"),
                    patch.object(worker_tasks, "SessionLocal", return_value=db3),
                    patch.object(worker_tasks, "extract_document", side_effect=_raise_exc),
                ):
                    with self.assertRaises(expected_exc):
                        worker_tasks.process_quiz_generation.run(str(job_id))
                self.assertEqual(job.status, "failed")
                self.assertEqual(
                    job.error_message,
                    "AI trả về dữ liệu không đúng định dạng. Vui lòng thử lại.",
                )
        finally:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)

    def test_worker_retries_chunk_once_on_value_error(self):
        import worker.tasks as worker_tasks
        from llm_adapter import QuizPayload, QuizQuestion
        from shared.models import Document, Job, Quiz

        job_id = uuid.uuid4()
        doc_id = uuid.uuid4()
        job = SimpleNamespace(
            id=job_id,
            document_id=doc_id,
            user_id=None,
            status="queued",
            provider="mock",
            model_name="mock-llm",
            question_count=1,
            difficulty="easy",
            focus_topics=None,
            custom_prompt=None,
            error_message=None,
            retry_count=0,
            llm_latency_ms=None,
            total_time_ms=None,
        )
        valid_payload = QuizPayload(
            topic_summary="Tóm tắt",
            questions=[
                QuizQuestion(
                    id=1,
                    question="Câu hỏi mẫu?",
                    options=["A. Một", "B. Hai", "C. Ba", "D. Bốn"],
                    correct_answer="A",
                    explanation="Giải thích.",
                )
            ],
        )
        calls = {"count": 0}

        class _FlakyAdapter:
            def __init__(self, *args, **kwargs):
                pass

            def generate(self, *args, **kwargs):
                calls["count"] += 1
                if calls["count"] == 1:
                    raise ValueError("LLM trả về 0 câu hỏi, nhưng yêu cầu 1 câu.")
                return {"payload": valid_payload, "model": "mock-llm", "latency_ms": 12}

        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
            tmp.write(b"fake")
            tmp_path = tmp.name

        try:
            doc = SimpleNamespace(id=doc_id, filename="sample.pdf", file_path=tmp_path, character_count=0)
            db = _ModelRouterSession({Job: job, Document: doc, Quiz: None})
            mock_report = SimpleNamespace(status="not_assessed", passed=False)
            with (
                patch.object(worker_tasks, "SessionLocal", return_value=db),
                patch.object(worker_tasks, "MultiLLMAdapter", _FlakyAdapter),
                patch.object(worker_tasks, "extract_document", return_value="Nội dung kiểm thử."),
                patch.object(worker_tasks, "prepare_quality", return_value=(None, None)),
                patch.object(worker_tasks, "check_quality", side_effect=lambda payload, *a: (payload, [mock_report])),
                patch.object(worker_tasks, "save_quality_reports"),
            ):
                result = worker_tasks.process_quiz_generation.run(str(job_id))
            self.assertEqual(result["status"], "completed")
            self.assertEqual(calls["count"], 2)
        finally:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)

    def test_worker_stops_after_max_retry_attempts(self):
        import worker.tasks as worker_tasks
        from shared.models import Job, Quiz

        job_id = uuid.uuid4()
        job = SimpleNamespace(
            id=job_id,
            document_id=uuid.uuid4(),
            status="processing",
            error_message=None,
            retry_count=3,
        )
        db = _ModelRouterSession({Job: job, Quiz: None})
        with patch.object(worker_tasks, "SessionLocal", return_value=db):
            result = worker_tasks.process_quiz_generation.run(str(job_id))
        self.assertEqual(result["status"], "failed")
        self.assertEqual(job.status, "failed")
        self.assertEqual(job.retry_count, 4)

    def test_json_object_parser_tolerates_thought_preamble_and_fails_closed(self):
        import json
        from quality.llm_evaluator import _parse_json_object

        with_thoughts = '**Analyzing**\n\nSome notes.\n\n{"duplicate_pairs":[{"first":3,"second":7,"reason":"same"}]}'
        parsed = _parse_json_object(with_thoughts)
        self.assertEqual(parsed["duplicate_pairs"][0]["first"], 3)

        # Truncated JSON must still fail closed.
        with self.assertRaises(json.JSONDecodeError):
            _parse_json_object('**Analyzing**\n\n{"duplicate_pairs":[{"first":3')
        # Trailing garbage after JSON must still fail closed.
        with self.assertRaises(json.JSONDecodeError):
            _parse_json_object('{"ok": true} trailing non-json text')

    def test_prompt_balances_answer_slots_across_parallel_single_question_calls(self):
        from collections import Counter
        from llm_adapter import MultiLLMAdapter

        adapter = MultiLLMAdapter(provider="mock")
        # 5 parallel single-question topic calls must span all 4 letters A/B/C/D
        assigned_5 = []
        for pos in range(1, 6):
            prompt = adapter._build_prompt(
                text=f"Nội dung chủ đề {pos}",
                num_questions=1,
                difficulty="progressive",
                question_start=pos,
                total_questions=5,
            )
            letter = MultiLLMAdapter._target_answer_letter(pos, 5)
            assigned_5.append(letter)
            self.assertIn(f"Câu {pos}/5: đặt đáp án đúng ở phương án {letter}", prompt)
            self.assertIn(f'"correct_answer": "{letter}"', prompt)
        self.assertEqual(set(assigned_5), {"A", "B", "C", "D"})

        # 20-question quiz must distribute A/B/C/D exactly 5 times each
        counts_20 = Counter(
            MultiLLMAdapter._target_answer_letter(pos, 20)
            for pos in range(1, 21)
        )
        self.assertEqual(dict(counts_20), {"A": 5, "B": 5, "C": 5, "D": 5})


if __name__ == "__main__":
    unittest.main()
