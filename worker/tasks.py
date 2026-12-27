from json import JSONDecodeError
import logging
import os
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from celery import Celery
from pydantic import ValidationError
from shared.database import SessionLocal
from shared.models import Job, Quiz, Question, Document
from preprocessor import extract_document
from chunking import chunk_text
from llm_adapter import MultiLLMAdapter, QuizPayload, QuizQuestion
from quality.llm_evaluator import JudgeError
from quality.source_validator import retrieve
from quality.worker_bridge import prepare_quality, check_quality, save_quality_reports

logger = logging.getLogger(__name__)
MAX_JOB_ATTEMPTS = 3

# 1. CELERY CONFIGURATION

celery_app = Celery(
    "quiz_tasks",
    broker=os.getenv("CELERY_BROKER_URL")
)

celery_app.conf.update(
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    broker_connection_retry_on_startup=True
)

# 2. CHUNK ALLOCATION

def allocate_chunks(chunks, num_questions):
    """Phan bo so cau hoi can sinh cho tung chunk."""

    if not chunks or num_questions <= 0:
        return []

    total_chunks = len(chunks)

    if total_chunks <= num_questions:
        base = num_questions // total_chunks
        remainder = num_questions % total_chunks

        return [
            (
                chunk,
                base + (1 if i < remainder else 0)
            )
            for i, chunk in enumerate(chunks)
        ]

    if num_questions == 1:
        indexes = [total_chunks // 2]
    else:
        indexes = [
            round(
                i * (total_chunks - 1) / (num_questions - 1)
            )
            for i in range(num_questions)
        ]

    return [
        (chunks[i], 1)
        for i in indexes
    ]

# 3. REMOVE DUPLICATE QUESTIONS

def remove_duplicate_questions(questions):
    """Loai bo cau hoi trung lap dua tren noi dung."""

    unique_questions = []
    seen = set()

    for question in questions:
        normalized = " ".join(
            question.question.casefold().split()
        )

        if not normalized:
            continue

        if normalized in seen:
            continue

        seen.add(normalized)
        unique_questions.append(question)

    return unique_questions

def build_generation_plan(
    chunks,
    num_questions: int,
    quality_blocks,
    quality_blueprint,
    focus_topics: str | None,
):
    """Build (text, anchor_text, question_count, question_start, item_focus) tasks."""
    if quality_blueprint is not None and quality_blocks:
        blocks = list(quality_blocks)
        block_by_id = {b.id: b for b in blocks}
        plan = []
        next_start = 1
        user_focus = focus_topics.strip() if focus_topics and focus_topics.strip() else None
        for topic in quality_blueprint.topics:
            candidates = retrieve(blocks, f"{topic.name} {topic.quote}", limit=3)
            anchor = block_by_id.get(topic.block_id)
            by_id = {b.id: b for b in candidates}
            if anchor is not None:
                by_id[anchor.id] = anchor
            ordered = sorted(by_id.values(), key=lambda b: b.start)
            text = "\n\n".join(b.text for b in ordered)
            anchor_text = anchor.text if anchor is not None else text
            item_focus = (
                f"{user_focus} — Chủ đề mục này: {topic.name}"
                if user_focus
                else topic.name
            )
            plan.append((text, anchor_text, topic.target, next_start, item_focus))
            next_start += topic.target
        if plan:
            return plan

    chunk_allocations = allocate_chunks(chunks, num_questions)
    plan = []
    next_start = 1
    for chunk, question_count in chunk_allocations:
        plan.append((chunk, chunk, question_count, next_start, focus_topics))
        next_start += question_count
    return plan


def _chunk_concurrency(provider: str, total_chunks: int) -> int:
    if provider == "mock" or total_chunks <= 1:
        return 1
    gemini_gateway = provider == "gemini" and bool((os.getenv("GEMINI_BASE_URL") or "").strip())
    default = 3 if (provider == "deepseek" or gemini_gateway) else 1
    try:
        workers = min(5, max(1, int(os.getenv("LLM_CHUNK_CONCURRENCY", str(default)))))
    except ValueError:
        workers = default
    return min(workers, total_chunks)


# 4. MAIN QUIZ GENERATION TASK

@celery_app.task(
    bind=True,
    max_retries=0,
    name="worker.tasks.process_quiz_generation"
)
def process_quiz_generation(self, job_id_str: str):
    # VALIDATE JOB ID

    try:
        job_uuid = uuid.UUID(str(job_id_str))
    except (ValueError, TypeError, AttributeError):
        return {
            "status": "invalid_job_id",
            "job_id": str(job_id_str)
        }

    db = SessionLocal()
    start_time = time.perf_counter()

    try:
        job = (
            db.query(Job)
            .filter(Job.id == job_uuid)
            .first()
        )

        if not job:
            return {
                "status": "job_not_found",
                "job_id": str(job_uuid)
            }

        existing_quiz = (
            db.query(Quiz)
            .filter(Quiz.job_id == job_uuid)
            .first()
        )

        if existing_quiz:
            job.status = "completed"
            job.error_message = None
            db.commit()

            return {
                "status": "completed",
                "job_id": str(job.id),
                "quiz_id": str(existing_quiz.id)
            }

        job.retry_count = (job.retry_count or 0) + 1
        if job.retry_count > MAX_JOB_ATTEMPTS:
            job.status = "failed"
            job.error_message = (
                "Tác vụ bị gián đoạn quá 3 lần; vui lòng thử lại với tài liệu nhỏ hơn."
            )
            db.commit()
            return {
                "status": "failed",
                "job_id": str(job.id),
                "error": job.error_message,
            }

        job.status = "processing"
        job.error_message = None
        db.commit()


        doc = (
            db.query(Document)
            .filter(Document.id == job.document_id)
            .first()
        )

        if not doc or not os.path.exists(doc.file_path):
            raise FileNotFoundError(
                "Tài liệu không tồn tại trên ổ đĩa chung"
            )

        with open(doc.file_path, "rb") as f:
            file_bytes = f.read()


        extracted_text = extract_document(
            file_bytes,
            doc.filename
        )

        if not extracted_text.strip():
            raise ValueError(
                "Không trích xuất được nội dung từ tài liệu"
            )

        doc.character_count = len(extracted_text)


        provider = getattr(job, "provider", None) or "mock"

        adapter = MultiLLMAdapter(
            provider=provider,
            model_name=job.model_name
        )

        num_questions = (
            getattr(job, "question_count", None) or 5
        )

        if not 1 <= num_questions <= 50:
            raise ValueError(
                "question_count phải nằm trong khoảng 1-50"
            )

        # Cau hinh do kho / chu de / prompt duoc luu tren Job.
        # Gia tri mac dinh giu tuong thich voi cac Job cu.
        difficulty = (
            getattr(job, "difficulty", None) or "progressive"
        )
        focus_topics = getattr(job, "focus_topics", None)
        custom_prompt = getattr(job, "custom_prompt", None)

        chunks = chunk_text(
            extracted_text,
            chunk_size=5000,
            overlap=300
        )

        if not chunks:
            raise ValueError(
                "Không có nội dung để tạo câu hỏi"
            )

        # Quality blueprint: plan before generating questions.
        quality_context = prepare_quality(
            extracted_text, num_questions, difficulty,
            focus_topics, custom_prompt, provider
        )
        quality_blocks, quality_blueprint = quality_context[0], quality_context[1]
        generation_prompt = custom_prompt
        if quality_blueprint is not None:
            generation_prompt = (custom_prompt or "") + "\n" + quality_blueprint.instruction()

        allocation_plan = build_generation_plan(
            chunks,
            num_questions,
            quality_blocks,
            quality_blueprint,
            focus_topics,
        )

        all_questions = []
        summaries = []
        total_llm_latency = 0

        def _generate_chunk(plan_item):
            text, anchor_text, question_count, question_start, item_focus = plan_item
            # Vi tri cau hoi tren TOAN BO de, khong reset do kho
            # tu dau moi khi chuyen sang chunk/chu de moi.
            options = dict(
                num_questions=question_count,
                difficulty=difficulty,
                focus_topics=item_focus,
                custom_prompt=generation_prompt,
                question_start=question_start,
                total_questions=num_questions,
            )
            current_text = text
            for attempt in range(2):
                try:
                    return adapter.generate(current_text, **options)
                except ValueError:
                    if attempt == 0:
                        continue
                    raise
                except Exception as exc:
                    if getattr(exc, "status_code", None) != 413 or current_text == anchor_text:
                        raise
                    current_text = anchor_text
                    return adapter.generate(current_text, **options)

        chunk_workers = _chunk_concurrency(provider, len(allocation_plan))
        if chunk_workers > 1:
            with ThreadPoolExecutor(max_workers=chunk_workers) as pool:
                chunk_results = list(pool.map(_generate_chunk, allocation_plan))
        else:
            chunk_results = [_generate_chunk(item) for item in allocation_plan]

        for result in chunk_results:
            payload_part = result["payload"]
            total_llm_latency += result["latency_ms"]

            if payload_part.topic_summary:
                summaries.append(
                    payload_part.topic_summary
                )

            all_questions.extend(payload_part.questions)

        all_questions = remove_duplicate_questions(
            all_questions
        )

        missing = num_questions - len(all_questions)


        if missing > 0:
            selected_text = "\n\n".join(
                dict.fromkeys(item[0] for item in allocation_plan)
            )

            extra_result = adapter.generate(
                selected_text,
                num_questions=missing,
                difficulty=difficulty,
                focus_topics=focus_topics,
                custom_prompt=generation_prompt,
                question_start=len(all_questions) + 1,
                total_questions=num_questions,
            )

            extra_payload = extra_result["payload"]

            total_llm_latency += (
                extra_result["latency_ms"]
            )

            all_questions.extend(
                extra_payload.questions
            )

            if extra_payload.topic_summary:
                summaries.append(
                    extra_payload.topic_summary
                )

            all_questions = remove_duplicate_questions(
                all_questions
            )


        if len(all_questions) < num_questions:
            raise ValueError(
                f"Chỉ tạo được {len(all_questions)}/"
                f"{num_questions} câu hỏi khác nhau"
            )

        all_questions = all_questions[:num_questions]


        final_questions = [
            QuizQuestion(
                id=index,
                question=q.question,
                options=q.options,
                correct_answer=q.correct_answer,
                explanation=q.explanation
            )
            for index, q in enumerate(
                all_questions,
                start=1
            )
        ]

        payload = QuizPayload(
            topic_summary="\n".join(
                dict.fromkeys(summaries)
            ),
            questions=final_questions
        )

        if not payload.questions:
            raise ValueError(
                "LLM không tạo được câu hỏi"
            )


        for q in payload.questions:
            if not q.question.strip():
                raise ValueError(
                    "Nội dung câu hỏi không được để trống"
                )

            if len(q.options) != 4:
                raise ValueError(
                    f"Câu hỏi '{q.question}' "
                    "không có đủ 4 lựa chọn"
                )

            if q.correct_answer not in ["A", "B", "C", "D"]:
                raise ValueError(
                    f"Đáp án '{q.correct_answer}' không hợp lệ"
                )


        # Evaluate and regenerate rejected questions before writing any Quiz row.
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

        new_quiz = Quiz(
            job_id=job.id,
            document_id=job.document_id,
            user_id=job.user_id,
            topic_summary=payload.topic_summary,
            question_count=len(payload.questions)
        )

        db.add(new_quiz)
        db.flush()

        for index, q in enumerate(
            payload.questions,
            start=1
        ):
            new_question = Question(
                quiz_id=new_quiz.id,
                question_order=index,
                question_text=q.question,
                option_a=q.options[0],
                option_b=q.options[1],
                option_c=q.options[2],
                option_d=q.options[3],
                correct_answer=q.correct_answer,
                explanation=q.explanation
            )

            db.add(new_question)


        job.status = "completed"
        job.llm_latency_ms = total_llm_latency
        job.total_time_ms = round(
            (time.perf_counter() - start_time) * 1000,
            2
        )
        job.error_message = None

        db.commit()

        return {
            "status": "completed",
            "job_id": str(job.id),
            "quiz_id": str(new_quiz.id),
            "question_count": len(payload.questions),
            "chunk_count": len(chunks),
            "llm_latency_ms": total_llm_latency,
            "total_time_ms": job.total_time_ms
        }

    except Exception as e:
        logger.exception("Quiz generation failed for job %s", job_uuid)
        db.rollback()

        try:
            job_update = (
                db.query(Job)
                .filter(Job.id == job_uuid)
                .first()
            )
            saved = (
                db.query(Quiz)
                .filter(Quiz.job_id == job_uuid)
                .first()
            )

            if job_update and saved:
                job_update.status = "completed"
                job_update.error_message = None
                db.commit()
                return {
                    "status": "completed",
                    "job_id": str(job_update.id),
                    "quiz_id": str(saved.id),
                }

            if job_update:
                if isinstance(e, FileNotFoundError):
                    error_text = "Tài liệu không tồn tại trên hệ thống lưu trữ."
                elif isinstance(e, (ValidationError, JSONDecodeError)):
                    error_text = "AI trả về dữ liệu không đúng định dạng. Vui lòng thử lại."
                elif isinstance(e, (ValueError, JudgeError)):
                    error_text = str(e)[:500]
                else:
                    error_text = "Lỗi hệ thống khi xử lý tài liệu. Vui lòng thử lại sau."
                job_update.status = "failed"
                job_update.error_message = error_text
                db.commit()

        except Exception:
            logger.exception("Failed to update job status for %s", job_uuid)
            db.rollback()

        raise

    finally:
        db.close()
