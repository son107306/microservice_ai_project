import os
import time
import uuid
from celery import Celery
from shared.database import SessionLocal
from shared.models import Job, Quiz, Question, Document
from preprocessor import extract_document
from chunking import chunk_text
from llm_adapter import MultiLLMAdapter, QuizPayload, QuizQuestion
from quality.worker_bridge import prepare_quality, check_quality, save_quality_reports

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
        quality_blueprint = quality_context[1]
        generation_prompt = custom_prompt
        if quality_blueprint is not None:
            generation_prompt = (custom_prompt or "") + "\n" + quality_blueprint.instruction()

        chunk_allocations = allocate_chunks(
            chunks,
            num_questions
        )

        all_questions = []
        summaries = []
        total_llm_latency = 0


        for chunk, question_count in chunk_allocations:
            # Vi tri cau hoi tren TOAN BO de, khong reset do kho
            # tu dau moi khi chuyen sang chunk moi.
            question_start = len(all_questions) + 1

            result = adapter.generate(
                chunk,
                num_questions=question_count,
                difficulty=difficulty,
                focus_topics=focus_topics,
                custom_prompt=generation_prompt,
                question_start=question_start,
                total_questions=num_questions,
            )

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
                chunk
                for chunk, _ in chunk_allocations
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
        db.rollback()

        try:
            job_update = (
                db.query(Job)
                .filter(Job.id == job_uuid)
                .first()
            )

            if job_update:
                job_update.status = "failed"
                job_update.error_message = str(e)
                db.commit()

        except Exception:
            db.rollback()

        raise

    finally:
        db.close()
