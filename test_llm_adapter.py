def main():
    from llm_adapter import MultiLLMAdapter

    adapter = MultiLLMAdapter(
        provider="mock"
    )

    result = adapter.generate(
        text="Đây là tài liệu dùng để kiểm thử bộ sinh câu hỏi.",
        num_questions=3
    )

    quiz = result["payload"]
    print("Model:", result["model"])
    print("Thời gian xử lý:", result["latency_ms"], "ms")
    print("Tóm tắt:", quiz.topic_summary)
    print("Số câu hỏi:", len(quiz.questions))

    for question in quiz.questions:
        print("\nCâu", question.id, ":", question.question)
        print("Các lựa chọn:", question.options)
        print("Đáp án:", question.correct_answer)
        print("Giải thích:", question.explanation)


if __name__ == "__main__":
    main()
