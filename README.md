# Hệ thống sinh câu hỏi trắc nghiệm từ tài liệu theo kiến trúc Microservices

**Project 1, Đại học Bách khoa Hà Nội** · Nguyễn Văn Sơn · MSSV `202416339` · Lớp `IT1-03-K69`

Giảng viên hướng dẫn Nguyễn Mạnh Tuấn · Trường Công nghệ Thông tin và Truyền thông

Hệ thống tiếp nhận PDF có lớp văn bản, DOCX và PPTX, rồi sinh câu hỏi trắc nghiệm qua tác vụ nền. Job Service trả `202 Accepted` cùng `job_id`. React theo dõi trạng thái, hiển thị kết quả, chấm điểm và hiện lời giải. Tuần 10 đã kiểm tra luồng Mock trên web, mở lại quiz Groq đủ 5 câu từ JSON và diễn tập khôi phục một Job Mock sau khi Worker bị dừng đột ngột.

## 1. Kiến trúc

```mermaid
flowchart TD
    UI["React và Vite"]
    CORE["Core Service · cổng 8001"]
    JOB["Job Service · cổng 8002"]
    MQ["RabbitMQ"]
    WORKER["Celery Worker và Quality Gate"]
    DB["PostgreSQL"]
    FILES["Volume shared_uploads"]
    PROVIDER["LLM API"]

    UI -->|Tải tài liệu và lấy quiz| CORE
    UI -->|Tạo Job và hỏi trạng thái| JOB
    JOB -->|Gửi task| MQ
    MQ -->|Giao task| WORKER
    CORE -->|Đọc và lưu metadata| DB
    JOB -->|Đọc tài liệu và trạng thái| DB
    WORKER -->|Cập nhật Job và lưu quiz| DB
    CORE -->|Ghi tài liệu| FILES
    WORKER -->|Đọc tài liệu| FILES
    WORKER -->|Sinh và kiểm định| PROVIDER
```

Core Service, Job Service và Worker chạy riêng trong Docker Compose, cùng dùng PostgreSQL. Core Service và Worker chia sẻ volume chứa tài liệu. Worker dùng PyMuPDF, python-docx và python-pptx để trích xuất, sau đó chia văn bản thành các đoạn có phần chồng lấn.

| Thư mục hoặc tệp | Trách nhiệm |
|---|---|
| [core_service/](core_service/) | FastAPI cho tài liệu và quiz |
| [job_service/](job_service/) | FastAPI tạo Job, gửi task và trả trạng thái |
| [worker/](worker/) | Celery xử lý nền và lưu kết quả |
| [quality/](quality/) | Ma trận nội dung, rubric, đối chiếu dẫn chứng, kiểm tra toán và sinh lại câu |
| [shared/](shared/), [alembic/](alembic/) | SQLAlchemy và migration PostgreSQL |
| [frontend/](frontend/) | React, Vite và proxy tới hai API |
| [load_tests/](load_tests/), [tests/](tests/) | Locust và kiểm thử đơn vị |
| [llm_adapter.py](llm_adapter.py) | Adapter Mock, Gemini, OpenAI-compatible và DeepSeek |

## 2. Chạy cục bộ trên Windows

Cần Docker Desktop có Docker Compose, Node.js (^20.19.0 hoặc từ 22.12.0 trở lên) và npm. Dùng Python 3.13 cho các lệnh kiểm thử cục bộ.

Từ thư mục gốc, sao chép cấu hình mẫu khi thiết lập lần đầu. Cấu hình dịch vụ nằm trong `.env`. Tệp `.env` đã có quy tắc bỏ qua trong Git.

```powershell
if (-not (Test-Path .\.env)) {
    Copy-Item .\.env.example .\.env
}
```

Điền các mật khẩu cục bộ trong `.env` rồi chạy Compose.

```powershell
docker compose config --quiet
if ($LASTEXITCODE -ne 0) { throw 'Compose config check failed.' }
docker compose up -d --build core-service
if ($LASTEXITCODE -ne 0) { throw 'Core Service did not start.' }
docker compose exec -T core-service alembic upgrade head
if ($LASTEXITCODE -ne 0) { throw 'Database migration failed.' }
docker compose up -d --build job-service worker-service
docker compose ps
```

Chạy migration trước khi dùng các endpoint đọc hoặc ghi database. Có thể kiểm tra revision bằng `docker compose exec -T core-service alembic current`. Với môi trường đã triển khai, dùng `docker compose start --wait` để khởi động lại các container hiện có.

Trong terminal thứ hai, khởi động giao diện từ thư mục gốc dự án.

```powershell
Set-Location .\frontend
npm.cmd ci
if ($LASTEXITCODE -ne 0) { throw 'npm ci failed.' }
npm.cmd run dev
```

Mở địa chỉ `Local` do Vite in ra, thường là [http://localhost:5173](http://localhost:5173). Chọn **Mock**, tải tài liệu trong `test_files`, tạo 5 câu, chọn đáp án rồi nộp bài để kiểm tra điểm và lời giải. Chế độ Mock kiểm tra luồng hạ tầng và cấu trúc câu hỏi.

### Chạy AI thật

Mẫu [.env.example](.env.example) có thông số cho Mock và hai khối cấu hình tùy chọn cho Groq hoặc Gemini. Chọn một cấu hình Judge cho Worker tại một thời điểm. Sau khi đổi cấu hình, tạo lại Worker để nạp biến môi trường mới. Nếu đang dùng Compose override, giữ cùng danh sách tệp Compose và số Worker khi tạo lại.

| Mục đích | Biến hoặc tham số |
|---|---|
| Sinh câu bằng Groq | `OPENAI_BASE_URL=https://api.groq.com/openai/v1` và `OPENAI_API_KEY`. Khi gửi Job, đặt `provider=openai`, `model_name=openai/gpt-oss-120b` |
| Chấm bằng Groq | `QUALITY_JUDGE_PROVIDER=openai_compatible`, `QUALITY_JUDGE_MODEL=openai/gpt-oss-20b`, `QUALITY_JUDGE_BASE_URL` và `QUALITY_JUDGE_API_KEY` |
| Sinh và chấm bằng Gemini | `GEMINI_API_KEY`, `QUALITY_JUDGE_PROVIDER=gemini` và `QUALITY_JUDGE_MODEL`. Với Job sinh câu, chọn `provider=gemini` và truyền model phù hợp với khóa API |
| Kích thước lô chấm | `QUALITY_BATCH_SIZE` điều khiển số câu ghép trong một yêu cầu Judge. Tuần 9 đã đo một lượt ghép lô và một lượt chấm từng câu |

Giao diện có Mock, Gemini và **Quiz lưu sẵn – Trình diễn**. Tạo Job Groq qua API hoặc Job Swagger. Với quiz có sẵn, gọi Core API để tải JSON rồi nạp vào chế độ **Quiz lưu sẵn – Trình diễn** trên web.

## 3. Đặc tả API

Tài liệu tương tác có tại [Core Swagger](http://localhost:8001/docs) và [Job Swagger](http://localhost:8002/docs).

| Service | Phương thức và đường dẫn | Đầu vào và kết quả |
|---|---|---|
| Core `8001` | `POST /api/v1/documents/upload` | Multipart `file`. Nhận PDF, DOCX, PPTX tối đa 10 MiB. Trả `200` và `document_id`. Sai đuôi trả `400`, quá dung lượng trả `413`. |
| Core `8001` | `GET /api/v1/documents/{document_id}` | Trả `200` và tên, loại, dung lượng tài liệu. UUID sai trả `400`, ID chưa có trả `404`. |
| Job `8002` | `POST /api/v1/jobs` | Nhận cấu hình từ query string. Trả `202` và `job_id` khi đã đưa task vào hàng đợi. UUID sai hoặc số câu ngoài phạm vi trả `400`, thiếu tài liệu trả `404`, lỗi gửi tới RabbitMQ trả `503`. |
| Job `8002` | `GET /api/v1/jobs/{job_id}` | Trả `200` và trạng thái `queued`, `processing`, `completed` hoặc `failed`. Kết quả hoàn tất có `quiz_id`. UUID sai trả `400`, ID chưa có trả `404`. |
| Core `8001` | `GET /api/v1/quizzes/{quiz_id}` | Trả `200`, `question_count` và danh sách câu hỏi gồm đáp án và giải thích. UUID sai trả `400`, ID chưa có trả `404`. |

Job API nhận `document_id`, `provider`, `model_name`, `question_count` từ 1–50 và `difficulty` là `progressive`, `easy`, `medium` hoặc `hard`. Có thể thêm `focus_topics` tối đa 500 ký tự và `custom_prompt` tối đa 2.000 ký tự. FastAPI trả `422` khi dữ liệu đầu vào sai kiểu hoặc sai ràng buộc khai báo. Giao diện cho chọn từ 5–40 câu.

## 4. Kiểm định và kết quả thử nghiệm

### Kiểm định quiz

Worker lập ma trận nội dung từ tài liệu trước khi sinh câu, sau đó kiểm tra cấu trúc, dẫn chứng, đáp án, độ khó, độ phủ chủ đề và trùng ý. Bộ kiểm tra toán độc lập hỗ trợ các dạng đã cài đặt, gồm tính định thức. Rubric có thang 100, ngưỡng 85, độ phủ tối thiểu 80% và các điều kiện bắt buộc ở mức câu. Đối với Job AI thật, Worker lưu quiz khi kiểm định đạt. Worker có thể sinh lại câu lỗi tối đa hai vòng và ghi báo cáo JSON vào `test_outputs/week7/quality_reports`. Quiz Mock đạt kiểm tra cấu trúc mang trạng thái `not_assessed`.

### Benchmark Mock tuần 8

11 lượt đo dùng cùng PDF Đại số và 5 câu mỗi quiz, với 1, 2 hoặc 4 Worker, mỗi Worker có 2 tiến trình xử lý. Có **270/270 Job hoàn tất** và **0 lỗi HTTP** trong 2.997 yêu cầu POST và GET. Bảng dưới đây lấy các lượt với 40 Job gửi gần đồng thời.

| Worker | P95 đầu-cuối (giây) | Thông lượng (quiz/giây) | RAM Worker cao nhất lấy mẫu (MiB) |
|---:|---:|---:|---:|
| 1 | 20,79 | 1,816 | 264,7 |
| 2 | 10,97 | 3,504 | 528,8 |
| 4 | 5,76–6,00 | 6,634–6,914 | 1.051,9–1.053,3 |

P95 đầu-cuối của Locust tính từ lúc gửi Job đến lần đọc trạng thái hoàn tất. `total_time_ms` trong Job là thời gian xử lý do Worker ghi. Minh chứng gồm `benchmark-20261204-224343.zip` và `Bao-cao-benchmark-tuan-8.pdf`. Kịch bản đo nằm trong [locustfile_tuan6.py](load_tests/locustfile_tuan6.py).

### Groq thật tuần 9

Hai lượt dùng cùng PDF Đại số, cùng model và 4 Worker, mỗi lượt gửi 1 Job tạo 5 câu.

| Cấu hình chấm | Trạng thái cuối | Thời gian quan sát (giây) | Chờ retry HTTP 429 (giây) |
|---|---|---:|---:|
| Ghép lô | `completed`, xác minh 5/5 dẫn chứng, 99,50/100 | 226,33 | 189 |
| Từng câu | `failed`, còn lỗi độ khó và trùng ý | 311,49 | 269 |

HTTP `429` chiếm khoảng 84–86% thời gian quan sát trong hai lượt. Mỗi cấu hình mới có một lượt và đi đến trạng thái khác nhau, nên chưa đủ dữ liệu để xếp hạng hiệu năng. Minh chứng kiểm định được lưu trong `week9-groq-quality-20261210-043409.zip`.

### Khôi phục Job tuần 10

Job Mock được tạo qua nghiệp vụ Job Service, gửi vào hàng đợi riêng và được giữ ở bước sinh câu để diễn tập. Trước khi tắt Worker thử nghiệm, Job ở `processing` và RabbitMQ ghi nhận `ready=0`, `unacknowledged=1`. Sau gián đoạn, RabbitMQ đưa lại message vào hàng đợi với `ready=1`, `unacknowledged=0`. Worker thứ hai hoàn tất cùng Job. Phát lại Job giữ cùng `quiz_id`, với 1 bản ghi quiz và 5 bản ghi câu hỏi.

Minh chứng Windows nằm trong `test_outputs/week10/week10-recovery-9d95f1c7b443.json`. Để lặp lại, dùng một `document_id` có sẵn trên máy chạy demo và chạy script bên dưới từ thư mục gốc.

```powershell
$documentId = '<document_id>'
& .\.venv\Scripts\python.exe .\scripts\week10-worker-recovery.py --document-id $documentId
```

## 5. Kiểm thử và kịch bản bảo vệ

Cài thư viện Python vào môi trường cục bộ rồi chạy bộ kiểm thử từ thư mục gốc. Trên Windows, `python -m unittest -q` đã chạy đạt 84/84 ca.

```powershell
python -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -r .\requirements.txt
& .\.venv\Scripts\python.exe -m unittest -q
```

Có thể kiểm tra riêng cấu trúc quiz đã lưu. Thay đường dẫn bằng tệp JSON lấy từ Core API.

```powershell
& .\.venv\Scripts\python.exe -m quality --mock --quiz .\test_outputs\week10\groq-demo-week9.json --count 5 --out .\test_outputs\week10\quality-structure.json
```

1. **Luồng trực tiếp.** Tải tài liệu trên React, chọn Mock, theo dõi Job, làm 5 câu, nộp bài và xem giải thích.
2. **Chất lượng AI thật.** Mở `groq-demo-week9.json` ở chế độ quiz lưu sẵn. Đối chiếu báo cáo 5/5 dẫn chứng và log retry HTTP `429` của Job đã đo.
3. **Khôi phục và chống ghi trùng.** Mở minh chứng JSON tuần 10. Giải thích late ACK, lúc message quay lại RabbitMQ và kiểm tra số bản ghi sau lượt phát lại.

## 6. Phạm vi và hướng phát triển

Docker Compose hiện dùng PostgreSQL chung và volume lưu trữ cục bộ. Mô hình triển khai nhiều máy có thể dùng kho đối tượng và ranh giới sở hữu dữ liệu riêng. Job được giao lại sẽ xử lý lại từ đầu. Lượt thử tuần 10 đánh giá một lần mất Worker khi Job đang chạy và một lần phát lại sau hoàn tất. Việc đo riêng thời gian chờ hàng đợi, lưu checkpoint từng đoạn và kiểm thử lỗi broker hoặc database là các hướng tiếp theo.

PDF dạng ảnh cần OCR, nằm ngoài phạm vi MVP. Một số biểu thức trong quiz hiển thị dưới dạng ký hiệu văn bản. Kết quả Locust áp dụng cho tải Mock đã đo, còn hai lượt Groq phục vụ kiểm chứng chức năng và phân tích giới hạn API.

Lịch sử tuần 2–6 và kết quả Baseline vẫn có tại [README ở mốc tuần 6](https://github.com/son107306/microservice_ai_project/blob/e5415a9/README.md).
