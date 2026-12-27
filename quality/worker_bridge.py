"""Small integration API for the existing Week 6 MultiLLMAdapter and QuizPayload."""
from .source_validator import make_blocks, retrieve
from .blueprint_cache import cached_blueprint
from .quality_gate import assess_and_repair, assess_mock
from .llm_evaluator import JsonJudge


def prepare_quality(source, count, difficulty, focus, custom_prompt, provider, judge=None):
    if provider == "mock":
        return None, None, None
    blocks = make_blocks(source)
    judge = judge or JsonJudge.from_env()
    blueprint = cached_blueprint(blocks, count, difficulty, focus, custom_prompt, judge)
    return blocks, blueprint, judge


def check_quality(payload, count, provider, context, adapter, max_rounds=2):
    if provider == "mock":
        return payload, [assess_mock(payload, count)]
    blocks, blueprint, judge = context

    def repair(old_question, topic, difficulty, feedback):
        candidates = retrieve(blocks, topic.name + " " + topic.quote, limit=3)
        # Include the known source block and remove duplicate windows.
        candidates = {b.id: b for b in candidates + [b for b in blocks if b.id == topic.block_id]}
        text = "\n\n".join(b.text for b in candidates.values())
        if difficulty == "hard":
            level_hint = (
                " Với mức độ KHÓ (Bloom analyze/evaluate): đưa ra tình huống thực tế hoặc so sánh 2–3 "
                "phương án/mô-đun/đặc tả cụ thể đòi hỏi phân tích đồng thời ít nhất 2 tiêu chí, chẩn đoán "
                "tổ hợp lỗi hoặc chọn phương án duy nhất thỏa mãn toàn bộ ràng buộc trong nguồn (không chỉ "
                "phân loại 1 khái niệm đơn lẻ, không tạo đánh đổi mơ hồ không xác định thứ hạng), và trong "
                "explanation chứng minh rõ vì sao 3 phương án còn lại sai."
            )
        elif difficulty == "easy":
            level_hint = (
                " Với mức độ DỄ: hỏi trực tiếp định nghĩa, khái niệm hoặc đặc điểm cơ bản nêu "
                "rõ trong nguồn (mức nhận biết/hiểu), không lồng tình huống vận dụng phức tạp."
            )
        else:
            level_hint = ""
        request = (blueprint.custom_prompt + "\nSinh một câu khác tự chứa dữ kiện." + level_hint
                   + " Không lặp lại câu cũ. Lỗi cần tránh: " + "; ".join(feedback)
                   + "\nCâu cũ: " + old_question.question)
        options = dict(num_questions=1, difficulty=difficulty, focus_topics=topic.name,
                       custom_prompt=request, question_start=1, total_questions=1)
        try:
            result = adapter.generate(text, **options)
        except Exception as exc:
            anchor = candidates.get(topic.block_id)
            if getattr(exc, "status_code", None) != 413 or anchor is None or anchor.text == text:
                raise
            print("[QUALITY] Repair HTTP 413; retry with the blueprint's evidence block", flush=True)
            result = adapter.generate(anchor.text, **options)
        return result["payload"].questions[0]

    return assess_and_repair(payload, blocks, blueprint, judge, repair, max_rounds)


def save_quality_reports(job_id, reports):
    """Write an audit file atomically to the mounted local evidence directory."""
    import json
    import os
    import uuid
    from pathlib import Path
    safe_id = str(uuid.UUID(str(job_id)))
    directory = Path(os.getenv("QUALITY_REPORT_DIR", "test_outputs/week7/quality_reports"))
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / f"{safe_id}.json"
    temp = directory / f"{safe_id}.{uuid.uuid4().hex}.tmp"
    try:
        temp.write_text(json.dumps([r.to_dict() for r in reports], ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temp, target)
    finally:
        if temp.exists():
            temp.unlink()
    return target
