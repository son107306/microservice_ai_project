TEXT = """
Trí tuệ nhân tạo (AI) là lĩnh vực khoa học máy tính
nghiên cứu việc tạo ra các hệ thống có khả năng thực hiện
những nhiệm vụ thường đòi hỏi trí thông minh của con người.
Machine Learning là một nhánh của AI, cho phép máy tính
học từ dữ liệu.
"""


def main():
    from llm_adapter import MultiLLMAdapter

    providers = ["openai", "deepseek"]

    for provider in providers:
        print(f"\n{'=' * 40}")
        print("ĐANG KIỂM TRA:", provider.upper())
        print("=" * 40)

        try:
            adapter = MultiLLMAdapter(provider=provider)

            result = adapter.generate(
                text=TEXT,
                num_questions=3
            )

            quiz = result["payload"]
            print("Model:", result["model"])
            print("Latency:", result["latency_ms"], "ms")
            print("Số câu hỏi:", len(quiz.questions))
            print("Câu hỏi đầu tiên:", quiz.questions[0].question)

        except Exception as e:
            print("LỖI:", str(e))


if __name__ == "__main__":
    main()
