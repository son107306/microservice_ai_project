# QuizGen — Hệ thống sinh câu hỏi trắc nghiệm từ tài liệu theo kiến trúc Microservices

**Project 1, Đại học Bách khoa Hà Nội** · Nguyễn Văn Sơn · MSSV `202416339` · Lớp `IT1-03-K69`

Giảng viên hướng dẫn: **Nguyễn Mạnh Tuấn** · Trường Công nghệ Thông tin và Truyền thông

Hệ thống tiếp nhận tài liệu học tập (PDF có lớp văn bản, DOCX, PPTX), xử lý bất đồng bộ qua hàng đợi **RabbitMQ + Celery Worker**, sinh câu hỏi trắc nghiệm bằng **DeepSeek** và kiểm định chất lượng chéo (**Cross-Model Quality Gate**) bằng **Gemini** kết hợp kiểm toán độc lập **SymPy**. Giao diện **React + Vite** hỗ trợ đăng ký/đăng nhập, lưu lịch sử bộ đề theo tài khoản, làm bài tương tác có cờ đánh dấu, chấm điểm trực quan, xem lời giải chi tiết và xuất đề thi **PDF (A4)**.

---

## 1. Kiến trúc hệ thống

```mermaid
flowchart TD
    UI["React + Vite Frontend (:5173)"]
    CORE["Core Service (:8001)<br/>Auth · Upload · Quiz & History"]
    JOB["Job Service (:8002)<br/>Tạo Job (202) · Trạng thái"]
    MQ["RabbitMQ Broker (:5672)"]
    WORKER["Celery Worker + Quality Gate<br/>Blueprint · SymPy · Auto-Repair"]
    DB["PostgreSQL (:5432)<br/>users · documents · jobs · quizzes · questions"]
    FILES["Docker Volume shared_uploads"]
    GEN["DeepSeek V4.1 Flash<br/>(Generator)"]
    JUDGE["Gemini 4 Hydrogen<br/>(Independent Evaluator)"]

    UI -->|Đăng nhập, tải tệp, lịch sử, lấy đề| CORE
    UI -->|Tạo Job và polling trạng thái| JOB
    JOB -->|Đưa task vào hàng đợi| MQ
    MQ -->|"Phân phối task (late ACK)"| WORKER
    CORE -->|Đọc/ghi user, document, quiz| DB
    JOB -->|Đọc/ghi trạng thái Job| DB
    WORKER -->|Lưu quiz và câu hỏi| DB
    CORE -->|Lưu tệp gốc| FILES
    WORKER -->|Đọc và trích xuất tệp| FILES
    WORKER -->|Sinh câu hỏi song song| GEN
    WORKER -->|Lập Blueprint và chấm chéo| JUDGE
```

### Cấu trúc thư mục

| Thư mục / Tệp | Vai trò |
|---|---|
| [core_service/](core_service/) | FastAPI (`:8001`): xác thực JWT, upload tài liệu, lấy chi tiết đề và lịch sử theo tài khoản |
| [job_service/](job_service/) | FastAPI (`:8002`): tạo Job (`202 Accepted`), gửi task tới RabbitMQ và tra cứu trạng thái |
| [worker/](worker/) | Celery Worker: trích xuất văn bản, sinh câu hỏi song song bám Blueprint, chạy Quality Gate và lưu DB |
| [quality/](quality/) | Phân hệ Quality Gate: Blueprint Map-Reduce + Cache, Batch Evaluation, Item Reuse, SymPy Math Validator, Auto-Repair |
| [shared/](shared/), [alembic/](alembic/) | SQLAlchemy ORM (`User`, `Document`, `Job`, `Quiz`, `Question`), mô-đun PBKDF2/JWT (`auth.py`) và Alembic migrations |
| [frontend/](frontend/) | Giao diện React + Vite (Tạo câu hỏi, Làm bài, Cờ đánh dấu, Kết quả Donut, Lịch sử đề, Xuất PDF A4) |
| [llm_adapter.py](llm_adapter.py) | Multi-LLM Adapter thống nhất cho **DeepSeek**, **Gemini** và **Mock** |
| [preprocessor.py](preprocessor.py), [chunking.py](chunking.py) | Trích xuất PDF (PyMuPDF), DOCX, PPTX và chia đoạn có phần chồng lấn |
| [tests/](tests/), [load_tests/](load_tests/) | Bộ 98 kiểm thử đơn vị (`unittest`), kiểm thử tải Locust và đề mẫu |
| [scripts/](scripts/), [examples/](examples/) | Kịch bản diễn tập khôi phục Worker mất kết nối và dữ liệu mẫu kiểm định |

---

## 2. Hướng dẫn chạy cục bộ trên Windows

### Yêu cầu môi trường
- **Docker Desktop** (kèm Docker Compose)
- **Node.js** `>= 22.12` và `npm`
- **Python 3.13** (nếu chạy bộ kiểm thử đơn vị cục bộ)

### Bước 1: Tạo tệp cấu hình `.env`
Từ thư mục gốc dự án:

```powershell
if (-not (Test-Path .\.env)) {
    Copy-Item .\.env.example .\.env
}
```

Điền đầy đủ các biến bắt buộc trong `.env`:
- **Hạ tầng & xác thực:** `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`, `RABBITMQ_USER`, `RABBITMQ_PASSWORD`, `AUTH_SECRET_KEY` (khóa HS256 JWT 64 ký tự hex).
- **AI sinh câu hỏi & Quality Gate (chỉ cần khi chạy DeepSeek/Gemini thật; chế độ Mock không cần API key):** `DEEPSEEK_API_KEY`, `DEEPSEEK_BASE_URL`, `DEEPSEEK_MODEL`, `GEMINI_API_KEY`, `GEMINI_BASE_URL`, `GEMINI_MODEL`, và nhóm biến giám khảo `QUALITY_JUDGE_PROVIDER`, `QUALITY_JUDGE_BASE_URL`, `QUALITY_JUDGE_MODEL`, `QUALITY_JUDGE_API_KEY` (xem chú thích chi tiết trong [.env.example](.env.example)).

### Bước 2: Khởi chạy Backend Microservices & nâng cấp CSDL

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

### Bước 3: Khởi chạy giao diện Frontend

Mở terminal thứ hai tại thư mục gốc:

```powershell
Set-Location .\frontend
npm.cmd ci
npm.cmd run dev
```

Mở trình duyệt tại **[http://localhost:5173](http://localhost:5173)**:
1. Bấm **Đăng nhập → Đăng ký** để tạo tài khoản lưu lịch sử bộ đề (hoặc dùng trực tiếp không cần đăng nhập ở chế độ khách).
2. Chọn tài liệu PDF/DOCX/PPTX trong `test_files/`, chọn số câu (`5`–`40`), mức độ (`Tăng dần` / `Dễ` / `Trung bình` / `Khó`) và nguồn tạo câu hỏi (**Mock**, **DeepSeek · V4.1 Flash**, **Gemini · 4 Hydrogen**, hoặc mở tệp **JSON** lưu sẵn).
3. Bấm **Tạo câu hỏi**, theo dõi tiến trình 4 bước, vào làm bài, đánh dấu câu phân vân, nộp bài xem biểu đồ kết quả + lời giải, hoặc bấm **Xuất PDF** để in đề thi và đáp án.

---

## 3. Đặc tả API

Tài liệu Swagger tương tác: [Core Service Swagger (`:8001/docs`)](http://localhost:8001/docs) · [Job Service Swagger (`:8002/docs`)](http://localhost:8002/docs)

| Service | Endpoint | Mô tả ngắn gọn |
|---|---|---|
| Core `8001` | `POST /api/v1/auth/register` | Đăng ký tài khoản mới (`full_name`, `email`, `password` băm PBKDF2-SHA256), trả JWT `201` |
| Core `8001` | `POST /api/v1/auth/login` | Đăng nhập, xác thực mật khẩu và trả HS256 JWT (`7` ngày) |
| Core `8001` | `GET /api/v1/auth/me` | Trả thông tin người dùng hiện tại từ Bearer token |
| Core `8001` | `POST /api/v1/documents/upload` | Upload multipart PDF/DOCX/PPTX (≤ 25 MB), hỗ trợ Optional Auth, trả `document_id` |
| Core `8001` | `GET /api/v1/documents/{document_id}` | Tra cứu metadata tài liệu (kiểm tra quyền sở hữu nếu tài liệu thuộc tài khoản) |
| Job `8002` | `POST /api/v1/jobs` | Tạo Job bất đồng bộ (`202 Accepted`), hỗ trợ `provider`, `question_count` (1–50), `difficulty`, `focus_topics`, `custom_prompt` |
| Job `8002` | `GET /api/v1/jobs/{job_id}` | Theo dõi trạng thái (`queued`, `processing`, `completed`, `failed`) và nhận `quiz_id` khi hoàn tất |
| Core `8001` | `GET /api/v1/quizzes` | Lấy danh sách lịch sử bộ câu hỏi của tài khoản đang đăng nhập (có tìm kiếm `?q=`) |
| Core `8001` | `GET /api/v1/quizzes/{quiz_id}` | Lấy trọn bộ câu hỏi, đáp án và lời giải chi tiết (kiểm tra quyền sở hữu với đề cá nhân) |
| Core `8001` | `DELETE /api/v1/quizzes/{quiz_id}` | Xóa bộ câu hỏi thuộc quyền sở hữu của người dùng khỏi lịch sử |

*(Cơ chế **Optional Auth**: yêu cầu có `Authorization: Bearer <token>` được gắn `user_id` và bảo vệ riêng tư; yêu cầu không token vẫn chạy bình thường cho chế độ khách và kịch bản đo tải Locust.)*

---

## 4. Quality Gate & Kết quả thực nghiệm

### Cơ chế kiểm định chất lượng (Fail-Closed Quality Gate)
1. **Lập Blueprint có dẫn chứng:** Tách tài liệu dài bằng Map-Reduce song song kèm **Blueprint Cache** (TTL 24h) và cơ chế tự phục hồi mã dẫn chứng.
2. **Sinh câu hỏi bám Blueprint song song:** Mỗi chủ đề nhận đúng khối nguồn đã xác minh, hướng tới bao phủ 100% ma trận ngay từ Vòng 0.
3. **Chấm chéo độc lập (Cross-Model):** Khi sinh đề bằng **DeepSeek V4.1 Flash**, **Gemini 4 Hydrogen** đóng vai trò giám khảo độc lập chấm theo lô (mặc định 5 câu/lô với cổng Anthropic hoặc DeepSeek chính chủ; SDK Gemini gốc mặc định 1 câu/lô nếu không đặt `QUALITY_BATCH_SIZE`), chạy chồng với bước kiểm tra trùng ngữ nghĩa và xác minh trích dẫn theo mã đoạn trích (`E1`, `E2`…). *(Lưu ý: nếu chọn trực tiếp nguồn **Gemini** trên giao diện thì cùng họ model Gemini sẽ đảm nhận cả sinh và chấm.)*
4. **Kiểm toán xác định (SymPy & `Fraction`):** Dùng **SymPy** tính lại định thức ma trận và Python **`Fraction`** kiểm tra biểu thức số học đúng định dạng, ghi đè kết luận nếu đáp án AI sai; các câu toán ngoài mẫu hỗ trợ giữ trạng thái `not_checked` và dựa vào giám khảo LLM.
5. **Tự sửa có giới hạn (Auto-Repair):** Tối đa 2 vòng sửa song song chỉ cho các câu chưa đạt (kèm nhận xét cụ thể của Judge), tái sử dụng kết quả các câu đã đạt (`Item Reuse`). Quiz chỉ được lưu DB khi đạt ngưỡng `>= 85/100`, độ phủ `>= 80%`, `0` lỗi từng câu.

### Kết quả thực nghiệm Cross-Model (Tuần 10)
Đo qua gateway `1gw.gwai.cloud` trên tài liệu thực tế `Chu_de_1.docx` (9.412 ký tự, 5 câu `Tăng dần từ dễ đến khó`) với **DeepSeek V4.1 Flash (Generator)** và **Gemini 4 Hydrogen (Evaluator)**:

| Giai đoạn | Thời gian | Ghi chú |
|---|---:|---|
| 1. Blueprint *(lần đầu / có Cache)* | `13,32s` / `0,00s` | 5 chủ đề `T1..T5` bám nguồn |
| 2. Sinh 5 câu song song | `22,95s` | 5/5 câu đúng vị trí độ khó |
| 3. Quality Gate *(chấm chéo Gemini)* | **`7,46s`** | 1 vòng đạt ngay (`passed`, **`99,25 / 100`**) |
| **Tổng đầu-cuối (Cold / Warm Cache)** | **`43,73s` / `30,41s`** | **5/5 dẫn chứng xác minh, 5/5 đúng Bloom (`remember` → `analyze`/`evaluate`)** |

- **Chi phí vận hành đo thực tế** (gateway `1gw.gwai.cloud`, đơn giá blended `$0.362 / 1M tokens`): khoảng `$0.0024 – $0.0032` credit / câu hỏi (~**3,6 – 4,8 VNĐ / câu** theo gói `15.000 VNĐ / $10 credit`), gồm cả sinh và kiểm định.

### Kết quả Benchmark chịu tải Locust (Tuần 8 — chế độ Mock)
11 lượt đo trên cùng tài liệu PDF Đại số (5 câu/quiz, 1/2/4 Worker × 2 tiến trình): **270/270 Job hoàn tất, 0 lỗi HTTP** trong 2.997 request.

| Số Worker | P95 đầu-cuối (giây) | Thông lượng (quiz/giây) | RAM Worker cực đại (MiB) |
|---:|---:|---:|---:|
| 1 | 20,79 | 1,816 | 264,7 |
| 2 | 10,97 | 3,504 | 528,8 |
| 4 | 5,76 – 6,00 | 6,634 – 6,914 | 1.051,9 – 1.053,3 |

### Diễn tập chịu lỗi & chống ghi trùng (Tuần 10)
Với `task_acks_late=True` và `task_reject_on_worker_lost=True`, khi Worker bị tắt giữa lúc đang xử lý, RabbitMQ tự trả message về hàng đợi cho Worker khác hoàn tất mà không mất Job; chạy lại Job đã hoàn tất giữ nguyên `quiz_id` (idempotent). Kịch bản tái lập:

```powershell
& .\.venv\Scripts\python.exe .\scripts\week10-worker-recovery.py --document-id <document_id>
```

---

## 5. Kiểm thử tự động

```powershell
# Tạo môi trường ảo cục bộ (lần đầu)
python -m venv .venv
& .\.venv\Scripts\pip.exe install -r requirements.txt

# Kiểm thử đơn vị Backend + Quality Gate + Auth + Worker
& .\.venv\Scripts\python.exe -m unittest -q

# Kiểm tra lint & build Frontend
Set-Location .\frontend
npm.cmd run lint
npm.cmd run build
```

---

## 6. Giới hạn hiện tại & Hướng phát triển
- **Tài liệu ảnh (scan) & độ dài văn bản:** Chưa tích hợp OCR cho PDF dạng ảnh (chỉ hỗ trợ PDF có lớp văn bản, DOCX, PPTX ≤ 25 MB); phân hệ Quality Gate giới hạn tối đa **120.000 ký tự văn bản** (~60–90 trang tài liệu tùy mật độ chữ) mỗi lần xử lý để giữ chi phí và ngữ cảnh ổn định.
- **Hạ tầng lưu trữ & CSDL dùng chung:** Hệ thống đang dùng shared Docker volume cục bộ, chung một PostgreSQL instance (shared database giữa Core/Job/Worker) và chưa tách RabbitMQ named volume; phiên bản mở rộng nhiều máy sẽ tách Object Storage (MinIO/S3), tách schema/CSDL theo từng service, dùng Outbox pattern và rút gọn vòng đời transaction trong Worker.
- **Bảo mật & triển khai Production:** JWT hiện lưu trong `localStorage` (hạn 7 ngày, chưa có refresh/revocation) và chưa bật rate limit/quota theo tài khoản; bước tiếp theo sẽ bổ sung Nginx reverse proxy, rate limiting, quota và triển khai Kubernetes kèm giám sát Prometheus/Grafana.
