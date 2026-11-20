# HỆ THỐNG SINH CÂU HỎI TRẮC NGHIỆM TỪ TÀI LIỆU THEO KIẾN TRÚC MICROSERVICES

> **Project 1 — Đại học Bách khoa Hà Nội**\
> **Trạng thái tài liệu:** Cập nhật tiến độ đến hết Tuần 6 (14/11–20/11/2026). Phân biệt rõ kết quả đã kiểm chứng và hạng mục chưa nghiệm thu; **chưa phải tuyên bố hoàn tất toàn bộ đồ án**.

## 1. Thông tin học phần

- **Sinh viên thực hiện:** Nguyễn Văn Sơn
- **MSSV:** `202416339`
- **Lớp:** `IT1-03-K69` (Hệ Cử nhân)
- **Giảng viên hướng dẫn:** Thầy Nguyễn Mạnh Tuấn
- **Đơn vị:** Trường Công nghệ Thông tin và Truyền thông, Đại học Bách khoa Hà Nội
- **Đề tài:** Thiết kế và xây dựng hệ thống sinh câu hỏi trắc nghiệm từ tài liệu theo kiến trúc Microservices, hỗ trợ xử lý tác vụ AI bất đồng bộ và đánh giá khả năng chịu tải.
- **Kho mã nguồn:** https://github.com/son107306/microservice_ai_project

## 2. Tổng quan dự án

Dự án xây dựng hệ thống tạo câu hỏi trắc nghiệm từ tài liệu học tập. Các tác vụ gọi LLM có thể kéo dài nên hệ thống **không chờ xử lý AI ngay trong HTTP request tạo Job**. Job Service tiếp nhận yêu cầu, trả mã Job; RabbitMQ phân phối tác vụ cho Celery Worker; kết quả được lưu trong PostgreSQL và truy xuất thông qua Core Service.

**Phạm vi MVP theo đề cương:** tài liệu PDF có lớp văn bản, không bao gồm OCR cho PDF scan. Bộ tiền xử lý đã có hỗ trợ DOCX và PPTX ở mức triển khai đã ghi nhận, nhưng kiểm thử E2E Tuần 5 dưới đây được thực hiện bằng **một PDF 7 trang**. Tại thời điểm kết thúc Tuần 5, chưa có bằng chứng kiểm thử tải 10/20/40 Job hoặc giao diện React; các công việc này được triển khai trong Tuần 6 (xem Mục 12).

### Công nghệ

| Thành phần | Công nghệ |
|---|---|
| Ngôn ngữ/API | Python, FastAPI |
| Xử lý bất đồng bộ | Celery, RabbitMQ |
| Cơ sở dữ liệu | PostgreSQL, SQLAlchemy ORM |
| Quản lý schema | Alembic |
| Trích xuất tài liệu | PyMuPDF (`fitz`), `python-docx`, `python-pptx` |
| Chia văn bản | Chunking có overlap |
| Tích hợp AI | LLM Adapter: Gemini, DeepSeek, OpenAI, Mock |
| Xác thực dữ liệu | Pydantic |
| Triển khai dịch vụ | Docker, Docker Compose |
| Giao diện và đo tải | React + Vite (Tuần 6), Locust (Tuần 6) |

## 3. Tiến độ phát triển dự án

### Tuần 2 (16/10/2026 – 23/10/2026): Đề cương và Baseline

- Hoàn thiện phạm vi MVP, lựa chọn tech stack và kiến trúc phân tách Core Service, Job Service, Worker.
- Thiết kế luồng đồng bộ PDF → trích xuất văn bản → LLM Adapter → xác thực JSON Quiz.
- Xác định schema câu hỏi và các chỉ số `extraction_time_ms`, `llm_latency_ms`, `total_time_ms`.
- Báo cáo Tuần 2 ghi nhận **đang hoàn thiện chạy thực nghiệm Baseline**; không suy diễn rằng toàn bộ phép đo đã hoàn tất ngay tại thời điểm nộp báo cáo đó.

### Tuần 3 (24/10/2026 – 30/10/2026): Microservices và Docker Compose

- Phân tách Job Service (cổng `8002`) và Core Service (cổng `8001`); khởi chạy thử bằng Docker Compose.
- Thiết lập API tạo Job và truy vấn trạng thái qua HTTP Polling.
- Mở rộng tiền xử lý DOCX, PPTX; bổ sung xử lý PDF handout 4 slide/trang khi cấu hình thích hợp và chuẩn hóa Unicode.
- Xây dựng tầng Multi-LLM Adapter có các provider Gemini, DeepSeek, OpenAI, Mock.
- Ở mốc Tuần 3, việc lưu Job bền vững và ghép RabbitMQ/Celery **chưa hoàn thành**, được triển khai ở các tuần sau.

### Tuần 4 (31/10/2026 – 06/11/2026): Bất đồng bộ và dữ liệu tập trung

- Tích hợp RabbitMQ và Celery Worker; triển khai luồng tạo Job → hàng đợi → Worker → PostgreSQL → Core API.
- Tạo các model `Document`, `Job`, `Quiz`, `Question` với SQLAlchemy ORM; sử dụng Alembic quản lý schema.
- Bổ sung xử lý transaction rollback, ACK và các biện pháp hạn chế ghi trùng ở mức đã triển khai.
- `98e0bbb3ce26` là mốc Alembic đã kiểm chứng của Tuần 5. Migration Tuần 6 nối tiếp từ revision này.
- Báo cáo Tuần 4 từng nêu “retry tối đa 3 lần” cho Worker; cấu hình thực tế cập nhật ở Tuần 5 là **Celery `max_retries=0`**, còn retry HTTP Gemini được SDK đảm nhiệm (xem mục 8).

### Tuần 5 (07/11/2026 – 13/11/2026): PDF nhiều trang, Chunking và Gemini E2E

- Xử lý PDF nhiều trang bằng PyMuPDF, làm sạch Unicode, đánh dấu trang, kiểm tra nội dung rỗng.
- Hoàn thiện `chunking.py`: `chunk_size = 5000` ký tự và `overlap = 300` ký tự; PDF thử nghiệm được tách thành **2 chunks**.
- Chuẩn hóa `QuizQuestion`/`QuizPayload` để kiểm tra bốn đáp án A–D, `correct_answer` và `explanation`.
- Đồng bộ giao diện trả kết quả LLM Adapter dạng `dict` với Worker; build và chạy Worker thành công.
- Chạy E2E thành công với **Mock** và **Gemini thật (`gemini-3.5-flash`)**; lưu và truy xuất Quiz/Questions qua Core API.
- Quan sát Gemini gặp HTTP **504** ở một lần gọi, SDK retry rồi thành công; không nhầm thành lỗi HTTP 503 ở phép thử này.
- Đối chiếu 5 câu hỏi sinh ra với PDF gốc; xác minh lại Job và Quiz qua API sau khi container khởi động lại.

### Tuần 6 (14/11/2026 – 20/11/2026): Locust, Horizontal Scaling và React

- Hoàn thành kiểm thử Mock tải đồng thời 10/20/40 Job bằng Locust và so sánh kịch bản 40 Job với 1 và 2 Worker.
- Với 40 Job, throughput tăng từ **1,852 lên 3,571 Quiz/s** (+92,8%) khi mở rộng từ 1 lên 2 Worker; E2E P95 giảm khoảng **45,7%**.
- Tạo **một giao diện React + Vite** thống nhất: tải tài liệu, tạo Job, polling, làm Quiz và chấm điểm; xác minh end-to-end với Mock trên website.
- Bổ sung cấu hình độ khó, chủ đề trọng tâm và prompt tùy chỉnh vào Job Service/Database; migration lên `b72c941a60e8 (head)`; xác minh Job lưu và đọc lại cấu hình.
- Đã kiểm thử độc lập Groq API; Gemini gặp 503 và đã chuẩn bị xử lý retry, tuy nhiên tích hợp Groq E2E, retry 503 và kiểm định chất lượng Quiz **chưa được nghiệm thu đầy đủ**.
- Chi tiết và minh chứng xem **Mục 12 – Tổng kết Tuần 6**.

## 4. Kiến trúc và cấu trúc mã nguồn

### Luồng xử lý bất đồng bộ

```text
Người dùng / Client
    |  (upload tài liệu, tạo job, polling trạng thái)
    +--> Core Service :8001 -- lưu/truy xuất Document, Quiz
    |
    +--> Job Service :8002 -- tạo Job ID / trạng thái
                 |
                 v
              RabbitMQ
                 |
                 v
          Celery Worker
            | Extract + Clean PDF
            | Chunking (5000, overlap 300)
            | LLM Adapter (Mock/Gemini/...)
            | Validate + Aggregate Questions
                 |
                 v
             PostgreSQL
          documents / jobs / quizzes / questions
                 |
                 v
          Core Service :8001 -- GET Quiz
```

### Những thư mục/tệp trọng tâm đã được ghi nhận

```text
microservice-project/
├── core_service/         # API tài liệu và Quiz
├── job_service/          # Tạo Job, đọc trạng thái
├── worker/               # Celery task: worker.tasks.process_quiz_generation
├── shared/               # Models và kết nối PostgreSQL
├── alembic/              # Migration/schema
├── frontend/             # React + Vite (Tuần 6)
├── load_tests/           # Locust benchmark (Tuần 6)
├── test_files/           # Tài liệu thử nghiệm nội bộ
├── preprocessor.py       # Trích xuất, chuẩn hóa tài liệu
├── chunking.py           # Chia đoạn có overlap
├── llm_adapter.py        # Gemini / DeepSeek / OpenAI / Mock
├── baseline_app.py       # Phiên bản Baseline (lịch sử)
├── docker-compose.yml
├── requirements.txt
└── README.md
```

Sơ đồ trên tập trung vào các tệp được nhắc trong báo cáo/bàn giao, **không thay thế việc kiểm tra cây thư mục Git thực tế**. Tệp `.env`, `.venv`, dữ liệu kiểm thử và bản dump database không được đưa vào GitHub.

## 5. API đã sử dụng

| Service | Method | Endpoint | Chức năng |
|---|---|---|---|
| Core (`8001`) | POST | `/api/v1/documents/upload` | Tải tài liệu |
| Core (`8001`) | GET | `/api/v1/documents/{document_id}` | Truy xuất thông tin Document |
| Core (`8001`) | GET | `/api/v1/quizzes/{quiz_id}` | Truy xuất bộ câu hỏi |
| Job (`8002`) | POST | `/api/v1/jobs` | Tạo Job và nhận mã Job |
| Job (`8002`) | GET | `/api/v1/jobs/{job_id}` | Theo dõi `queued` / `processing` / `completed` / `failed` |

Swagger: `http://localhost:8001/docs` và `http://localhost:8002/docs`.

`POST /api/v1/jobs` nhận query parameters `document_id`, `provider`, `model_name`, `question_count` (1–50), `difficulty` (`progressive/easy/medium/hard`), `focus_topics` (tối đa 500 ký tự) và `custom_prompt` (tối đa 2.000 ký tự). Job Service trả `202` cùng `job_id`. Khi Job hoàn tất, API trạng thái trả `quiz_id` để lấy kết quả từ Core Service.

> **Lưu ý:** Một số endpoint `/health` có thể trả HTTP 404 trong trạng thái bàn giao Tuần 5. Không dùng kết quả 404 tại `/health` làm bằng chứng duy nhất kết luận container hoặc service ngừng hoạt động; nên đối chiếu với `docker compose ps -a`, `/docs` và endpoint thực tế.

## 6. Hướng dẫn chạy và kiểm tra (Windows PowerShell)

### Yêu cầu

- Windows, PowerShell, Docker Desktop có Docker Compose.
- Node.js tương thích với Vite (`^20.19.0` hoặc `>=22.12.0`) và npm cho frontend. Python dùng để chạy Locust hoặc các kiểm tra cục bộ.
- `.env` ở thư mục gốc có `POSTGRES_PASSWORD`, `RABBITMQ_USER` và `RABBITMQ_PASSWORD`. Cấu hình `GEMINI_API_KEY` khi dùng Gemini. Giữ API key và mật khẩu ở backend.

### Chạy hệ thống đang có

```powershell
# Chạy tại thư mục gốc sau khi Docker Desktop đã khởi động
docker compose up -d --build core-service
docker compose exec -T core-service alembic upgrade head
docker compose up -d --build job-service worker-service
docker compose ps
```

Không dùng `docker compose down -v` để khắc phục lỗi thông thường vì có thể xóa volume chứa dữ liệu. Không tự đổi số worker, migration hoặc các giá trị trong `.env` để chạy lại phép thử cũ.

### Kiểm tra lại Job/Quiz đã có — không phát sinh tác vụ AI mới

Các mã dưới đây là **ID của dữ liệu kiểm thử đã được xác nhận**, không phải ID cố định cho mọi lần triển khai.

```powershell
$jobId = "59856f10-1cc1-4c72-a6ac-d6595085c7dc"
$quizId = "8060c874-9543-4755-aba8-7afb238fa994"

Invoke-RestMethod "http://localhost:8002/api/v1/jobs/$jobId" | Format-List

$quiz = Invoke-RestMethod "http://localhost:8001/api/v1/quizzes/$quizId"
$quiz | Select-Object quiz_id, job_id, question_count, `
    @{Name="actual_questions";Expression={@($_.questions).Count}} | Format-List

# Lưu JSON để xem UTF-8 trong VS Code (tùy chọn)
curl.exe -sS "http://localhost:8001/api/v1/quizzes/$quizId" -o gemini_quiz.json
code gemini_quiz.json
```

Nếu PowerShell hiển thị dấu tiếng Việt sai nhưng JSON mở trong VS Code đúng UTF-8, cần phân biệt **lỗi hiển thị terminal** với **lỗi dữ liệu API**.

### Database/Alembic

Kiểm tra schema bằng `docker compose exec -T core-service alembic current`. Mốc Tuần 5 là `98e0bbb3ce26` và mốc Tuần 6 là `b72c941a60e8 (head)`.

## 7. Kết quả Baseline — tham chiếu từ README trước Tuần 5

README cũ ghi nhận số liệu thử nghiệm Baseline với tài liệu *Cơ học – Cân bằng của vật rắn* như sau:

| Chỉ số | Giá trị ghi trong README cũ |
|---|---:|
| Extraction Time | 66,54 ms |
| LLM Latency | 105.049,54 ms |
| Total Time | 105.116,23 ms |

Các số liệu này được **giữ để bảo toàn lịch sử README**. Báo cáo Tuần 2 tại thời điểm nộp vẫn mô tả công đoạn đo Baseline là đang hoàn thiện; khi sử dụng số liệu trên cho báo cáo cuối kỳ nên đối chiếu lại log/minh chứng Baseline tương ứng. Không coi Baseline này là phép thử song song trực tiếp với dữ liệu Tuần 5 (khác tài liệu đầu vào).

## 8. Kết quả kiểm thử End-to-End — Tuần 5

**Tài liệu:** `Giải_đề_cuối_kì_Đại_số_2023_1.pdf` (PDF có lớp văn bản, 7 trang, 268.906 byte).\
**Trích xuất:** 9.397 ký tự thô theo trang `[1464, 1198, 1449, 1510, 1586, 1535, 655]`, 9.500 ký tự sau tiền xử lý.\
**Chunking:** `chunk_size=5000`, `overlap=300`, tổng cộng **2 chunks**.

| Chỉ số | Mock | Gemini |
|---|---:|---:|
| Provider | `mock` | `gemini` |
| Model | Giả lập | `gemini-3.5-flash` |
| Trạng thái Job | `completed` | `completed` |
| Số câu hỏi | 5 | 5 |
| Số chunks | 2 | 2 |
| Tổng LLM latency | 1.001 ms | 104.890 ms |
| Tổng thời gian | 1.175,32 ms | 105.430,81 ms |
| `error_message` cuối cùng | `null` | `null` |

**Mã kiểm thử (tham chiếu khi cần):**

| Provider | Job ID | Quiz ID |
|---|---|---|
| Mock | `e23f9cef-c72b-4cbf-82df-fa8f9498c00f` | `a693d295-3b46-4ec5-9848-a297dd92bbba` |
| Gemini | `59856f10-1cc1-4c72-a6ac-d6595085c7dc` | `8060c874-9543-4755-aba8-7afb238fa994` |

### Retry và cơ chế tin cậy đang dùng

- Celery task: `worker.tasks.process_quiz_generation` với `max_retries=0` (không retry toàn bộ task bằng Celery).
- Gemini SDK có `HttpRetryOptions`: `attempts=2` (tính cả lần thử đầu), `initial_delay=1.0`, `max_delay=4.0`, `exp_base=2.0`, `jitter=1.0`; retry các mã HTTP `[408, 429, 500, 502, 503, 504]` theo cấu hình SDK.
- Trong Job Gemini đã ghi nhận **HTTP 504**, SDK thử lại, sau đó nhận HTTP 200 và Job hoàn thành.
- Lượt chạy Tuần 5 dùng Worker prefork với `concurrency=20`. Cấu hình Compose Tuần 6 đặt `concurrency=2` mỗi container để đo khi scale. Worker dùng late ACK, reject worker lost và prefetch multiplier bằng 1.
- **Chưa có persistence tiến độ từng chunk để resume độc lập** khi Worker bị gián đoạn. Chưa có bằng chứng kiểm thử đầy đủ các kịch bản Worker chết, mất RabbitMQ hoặc lỗi DB trong Tuần 5.

### Xác minh dữ liệu sau khi các container khởi động lại

- Job Service trả Job Gemini `status=completed`, `total_time_ms=105430.81`, `error_message=null` và đúng `quiz_id`.
- Core Service tiếp tục trả đúng `quiz_id`, `job_id`, `question_count=5` và danh sách có thực tế **5 câu hỏi**.
- Việc này xác nhận truy xuất lại dữ liệu đã lưu; **không chứng minh** tính năng resume khi một Job đang thực thi bị gián đoạn.
- Số liệu E2E này là của các lần chạy riêng lẻ, **không phải benchmark throughput/concurrency**.

## 9. Đánh giá nội dung Quiz Gemini so với PDF nguồn

Đã đối chiếu JSON Quiz Gemini gồm 5 câu với PDF Đại số 2023.1 và lời giải trong cùng PDF:

| Câu Gemini | Chủ đề | Đáp án trong JSON | Kết quả đối chiếu |
|---|---|---|---|
| 1 | Quy ước `Arg(z)` và `arg(z)` | A | Phù hợp quy ước trong PDF |
| 2 | Điều kiện hệ phương trình có nghiệm | B: `m=-2` | Đúng với phép khử Gauss |
| 3 | Hạng ma trận nhỏ nhất | C: `m=5` | Đúng với phép khử Gauss |
| 4 | Trị riêng của `p(A)=(A+2I)^4` | A: `1, 16, 4096` | Đúng với định lý phổ |
| 5 | Hai không gian sinh bằng nhau trong `P2[x]` | B: `m=5` | Đúng theo hệ vector dùng ở lời giải PDF |

**Kiểm tra cấu trúc:** 5/5 câu có nội dung, bốn lựa chọn, `correct_answer` thuộc A–D và `explanation` không rỗng; không có cặp câu hỏi trùng nguyên văn trong bộ 5 câu. Tiếng Việt của JSON được xác nhận hiển thị đúng khi tải file và mở trong VS Code.

**Hạn chế chất lượng:**

1. Câu Gemini 2 và 3 dẫn chiếu “hệ phương trình/ma trận trong tài liệu” nhưng không chép đủ dữ kiện, nên không tự giải được nếu tách khỏi PDF.
2. Explanation câu Gemini 5 cần lập luận chặt hơn về không gian sinh và tính độc lập tuyến tính.
3. PDF nguồn có khác biệt: đề Câu 7 ở trang 1 ghi `-3x^3` cho một phần tử thuộc `P2[x]`, trong khi phần lời giải dùng `-3x^2`; câu Gemini 5 theo phần lời giải. Phần lời giải Câu 8 còn có một dòng ghi trị riêng `2` thay vì `6`, dù phép tính và kết luận đúng là `-1, 0, 6`.

Kết luận **5/5 đáp án đúng trong bộ mẫu đã kiểm chứng**, không suy ra độ chính xác 100% trên các tài liệu hoặc Job khác.

## 10. Giới hạn ghi nhận đến cuối Tuần 5 (lưu lịch sử)

- **Chưa OCR:** PDF scan không có lớp văn bản chưa được hỗ trợ trong MVP.
- **Ở cuối Tuần 5 chưa có số liệu Locust** 10/20/40 Job; Tuần 6 đã bổ sung kiểm thử 1 và 2 Worker (chưa kiểm thử 4 Worker), xem Mục 12.
- **Chưa chứng minh toàn diện lỗi hạ tầng**: dừng Worker giữa Job, mất RabbitMQ/DB và khôi phục từng chunk.
- **Chất lượng câu hỏi** cần được cải tiến để tự chứa dữ kiện gốc, hạn chế trùng lặp ngữ nghĩa và tăng tính chặt chẽ của lời giải.
- **Thời gian LLM** phụ thuộc nhà cung cấp, hạn mức và độ dài ngữ cảnh; một lần đo 105 giây không đủ để kết luận hiệu năng tổng quát.
- **React và Locust** chưa hoàn thiện trong Tuần 5 nhưng đã có kết quả triển khai/kiểm thử ở Tuần 6; **MinIO** chưa được xác nhận triển khai.

## 11. Định hướng ghi nhận sau Tuần 5 (lưu lịch sử)

Kế hoạch tại thời điểm cuối Tuần 5 tập trung vào kiểm thử tải Mock bằng Locust, phân tích khả năng chịu tải, đánh giá cấu hình Worker, bổ sung kịch bản lỗi và đo metric. **Đây là định hướng được ghi nhận ở thời điểm kết thúc Tuần 5; kết quả triển khai thực tế Tuần 6 được tổng hợp ở Mục 12.**

## 12. Tổng kết Tuần 6 (14/11–20/11/2026): Locust, Scaling, React và cấu hình Quiz

> **Phạm vi:** Tổng kết công việc đã thực hiện trong Tuần 6. Phân biệt rõ phép thử đã xác minh, chức năng đã tích hợp và hạng mục chưa nghiệm thu. Đây là báo cáo tiến độ, **không phải khẳng định hệ thống đã hoàn tất**.

### 12.1. Mục tiêu và kết quả

| Hạng mục | Trạng thái đến cuối Tuần 6 | Bằng chứng/ghi chú |
|---|---|---|
| Chạy tải Mock bằng Locust với 10/20/40 Job | **Đã kiểm chứng** | 70/70 Job hoàn thành trong ba kịch bản 1 Worker; không có HTTP failure trong số liệu được ghi nhận |
| Đánh giá horizontal scaling từ 1 lên 2 Celery Worker | **Đã kiểm chứng** | 40/40 Job hoàn thành với 2 Worker; cả hai Worker có dấu vết nhận và xử lý task |
| Frontend React + Vite duy nhất, kết nối hai service | **Đã chạy** | Vite cổng 5173, proxy Core :8001 và Job :8002; kiểm tra proxy Job trả 400 do UUID cố ý không hợp lệ |
| Upload tài liệu → tạo Job → polling → nhận Quiz trên Web | **Đã được người thực hiện xác nhận chạy thành công** | Luồng E2E với Mock; UI có chọn số câu 5–40, làm trắc nghiệm, chấm điểm và hiển thị lời giải |
| Lưu cấu hình độ khó/chủ đề/prompt của Job | **Đã kiểm chứng** | Alembic `b72c941a60e8 (head)`; Job thử nghiệm `completed` với `difficulty=hard`, `focus_topics=matrix`, `custom_prompt=calculation` |
| Truyền cấu hình từ giao diện đến Worker/LLM Adapter | **Đã chỉnh sửa mã và giao diện đã chạy** | Chưa có đánh giá độc lập chứng minh mức khó/chủ đề thực tế được LLM đáp ứng |
| Xử lý retry 503 của Gemini | **Đã đề xuất/cung cấp bản sửa** | Cần xác minh bản sửa đã được áp dụng và kiểm thử các nhánh `retrying`, `completed`, `failed` trên hệ thống thực |
| Groq `openai/gpt-oss-20b` | **API độc lập đã gọi thành công** | Chưa coi là tích hợp E2E được kiểm chứng qua Worker/React; mẫu toán do model sinh có **đáp án sai** |
| OCR, đăng nhập/phân quyền, lưu lịch sử người dùng, Quality Gate | **Chưa hoàn thiện** | Chuyển sang giai đoạn tiếp theo; không công bố là chức năng đã nghiệm thu |

### 12.2. Kiểm thử tải Locust (Mock Provider)

Các kịch bản dùng cùng một PDF có lớp văn bản, 5 câu mỗi Job và cùng `concurrency=2` mỗi container Worker. Mỗi user Locust gửi một Job, rồi hỏi trạng thái mỗi 0,5 giây. E2E P95 tính từ lúc gửi đến khi Locust thấy `completed`. Bảng ghi một lượt đo cho mỗi cấu hình và tổng cộng 110 Job Mock hoàn tất.

| Worker | Số Job | HTTP 202 / Completed | POST P95 (ms) | E2E P95 (ms) | Cửa sổ quan sát (s) | Throughput (Quiz/s) |
|---:|---:|---:|---:|---:|---:|---:|
| 1 | 10 | 10 / 10 | 254,59 | 5.992,76 | 6,006 | 1,665 |
| 1 | 20 | 20 / 20 | 240,06 | 10.693,23 | 10,722 | 1,865 |
| 1 | 40 | 40 / 40 | 511,65 | 20.546,94 | 21,595 | 1,852 |
| 2 | 40 | 40 / 40 | 458,38 | 11.147,86 | 11,203 | 3,571 |

**Đối chiếu tại mức 40 Job:** throughput tăng từ 1,852 lên 3,571 Quiz/s (**khoảng +92,8%**), còn E2E P95 giảm từ 20.546,94 xuống 11.147,86 ms (**khoảng −45,7%**). Không ghi nhận HTTP failure trong các lần chạy được tổng hợp. Kết quả hỗ trợ nhận định hệ thống hưởng lợi từ horizontal scaling trong **điều kiện thử nghiệm này**, chưa đủ để dự báo hiệu năng ở tải thực tế hay khẳng định mở rộng tuyến tính ở mọi mức tải.

- Kịch bản thử tải nằm trong [`load_tests/locustfile_tuan6.py`](load_tests/locustfile_tuan6.py). Đặt `QUIZ_DOCUMENT_ID` bằng ID của PDF đã tải lên và `QUIZ_RUN_DIR` bằng thư mục kết quả mới cho mỗi lượt.
- Minh chứng kết quả đã nén trên máy phát triển thành `test_outputs/week6_evidence_20261119-002633.zip` (30 file được đối chiếu trước khi dọn 5 thư mục kết quả). **Không đưa archive, CSV/log nhạy cảm hoặc file backup lên Git**.
- Cấu hình Week 6 cho `worker-service` bỏ `container_name` để cho phép `docker compose up -d --scale worker-service=2`, và dùng Celery concurrency 2 trên mỗi instance. Kiểm tra lại cấu hình Compose thực tế trước khi tái chạy benchmark.

Ví dụ chạy lại lượt 10 Job với một Worker từ thư mục gốc. Dùng Python đã cài Locust và thay giá trị `QUIZ_DOCUMENT_ID` bằng `document_id` từ API upload.

```powershell
docker compose up -d --no-deps --scale worker-service=1 worker-service
$env:QUIZ_DOCUMENT_ID = '<document_id>'
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss-fff'
$env:QUIZ_RUN_DIR = (New-Item -ItemType Directory -Path ".\test_outputs\week6\w1_n10_$stamp" -Force).FullName
python -m locust -f .\load_tests\locustfile_tuan6.py --headless --host http://localhost:8002 -u 10 -r 10 --run-time 3m --csv "$env:QUIZ_RUN_DIR\locust"
```

### 12.3. Frontend React thống nhất

- Tạo ứng dụng React sử dụng Vite; truy cập `http://localhost:5173/`.
- Chỉ dùng **một ứng dụng frontend**, không tách Core Service và Job Service thành hai website.
- Vite proxy ánh xạ `/api/v1/documents` và `/api/v1/quizzes` sang Core Service `:8001`, `/api/v1/jobs` sang Job Service `:8002`.
- Giao diện MVP hỗ trợ chọn/kéo thả file PDF/DOCX/PPTX (giới hạn upload 10 MB), chọn 5–40 câu, theo dõi `queued`/`processing`/`completed`/`failed`, hiển thị Quiz, làm bài, chấm điểm và lời giải.
- Bảng số câu đánh dấu câu đã trả lời, hỗ trợ nhảy tới một câu và cuộn đến câu trống đầu tiên khi nộp thiếu.
- Biểu mẫu mặc định dùng Mock. Khi chọn Gemini, frontend gửi model `gemini-3.8-flash` và Worker dùng API key từ môi trường backend.
- Có các trường cấu hình độ khó (`progressive`, `easy`, `medium`, `hard`), nội dung trọng tâm và prompt tùy chỉnh; nếu bỏ trống sẽ dùng cấu hình mặc định. Chưa kết luận AI thực tế luôn đáp ứng độ khó hoặc tính đúng đắn.
- Giao diện đã chạy và tạo Quiz qua Mock theo xác nhận của người thực hiện; thiết kế hiện tại là bản MVP và sẽ tiếp tục cải thiện.

### 12.4. Job Service, PostgreSQL và migration

- Thêm ba cột trong bảng `jobs`: `difficulty` (mặc định `progressive`), `focus_topics` (nullable), `custom_prompt` (nullable).
- Tạo migration `b72c941a60e8_add_job_quiz_options.py`, từ revision `98e0bbb3ce26`; đã chạy `alembic upgrade head` thành công và đối chiếu `alembic current` = `b72c941a60e8 (head)`.
- Đã sao lưu PostgreSQL trước migration: `test_outputs/week6/backups/quiz_before_options.dump` (35.168 byte, chỉ giữ nội bộ).
- Job Service nhận và trả các trường mới. Ví dụ xác nhận: Job `4c151d52-8d3d-4556-9c1c-1979e154833f`, trạng thái `completed`, cấu hình `hard / matrix / calculation`, Quiz ID `755ceea4-6646-4be7-a0ad-b1284329924c`.
- API vẫn duy trì chế độ mặc định để các lời gọi không có cấu hình mới không phải thay đổi.

### 12.5. Thử nghiệm nhà cung cấp AI và các vấn đề phát hiện

- Gemini đã xuất hiện HTTP 503 `UNAVAILABLE` do nhu cầu cao. Đã thiết kế hướng xử lý retry giới hạn bằng backoff/jitter và trạng thái thân thiện với người dùng; **cần nghiệm thu thực tế** trước khi tuyên bố tính năng retry/fallback hoàn tất.
- SDK Gemini hiện thử tối đa hai lần gọi cho mỗi lượt, tính cả lần đầu. Celery vẫn đặt `max_retries=0`, nên cơ chế `retrying` cho toàn Job còn ở mức đề xuất.
- OpenAI trả `200` khi truy vấn thông tin `gpt-4o-mini`. Lần thử sinh một câu từ terminal trả `429 credit_balance_exhausted`, nên chưa có kết quả sinh Quiz qua OpenAI ở lần thử này.
- Thử nghiệm **Groq API độc lập** bằng OpenAI SDK với `base_url=https://api.groq.com/openai/v1`, model `openai/gpt-oss-20b`: request thành công và trả câu hỏi có lời giải. Tuy nhiên model đã đưa một bài tính định thức có đáp án sai (định thức đúng là `-24` nhưng chọn `1`). Trường hợp này được giữ làm dữ liệu phản ví dụ kiểm thử cho Tuần 7.
- Chưa có bằng chứng xác nhận **tích hợp Groq E2E qua React/Celery** hoặc hệ thống tự động kiểm định tính đúng đắn toán học. Không coi output có JSON hợp lệ là đạt chất lượng học thuật.

### 12.6. Chạy lại hệ thống và kiểm tra cơ bản

```powershell
# Sau khi chạy backend theo Mục 6, mở terminal tại thư mục gốc
cd frontend
npm.cmd ci
npm.cmd run lint
npm.cmd run build
npm.cmd run dev
# Mở http://localhost:5173/
```

Các đầu mối: Core API `http://localhost:8001/docs`, Job API `http://localhost:8002/docs`, RabbitMQ Management `http://localhost:15672`. Không chạy `docker compose down -v` chỉ để sửa lỗi thường gặp vì có nguy cơ mất dữ liệu.

### 12.7. Chuyển tiếp Tuần 7 – chưa triển khai

**Ưu tiên:** `Quiz Quality Assurance` (Quality Gate) trước khi mở rộng thêm tính năng. Các đầu việc dự kiến: đánh giá cấu trúc, độ chính xác đáp án và lời giải, đối chiếu với tài liệu nguồn, xác minh toán học bằng SymPy khi phù hợp, đánh giá ngữ nghĩa có giới hạn bằng LLM, sinh lại câu không đạt, lưu báo cáo chất lượng và xây tập câu hỏi có đáp án chuẩn để đo chất lượng thực tế.

Tiêu chuẩn đề xuất ban đầu: thang 100 điểm với nhóm tiêu chí tính chính xác (30), bám nguồn (25), đủ dữ kiện (15), giải thích (10), phương án nhiễu (10), độ khó (5) và đa dạng/không trùng (5). Ngưỡng mục tiêu 85/100 **chỉ mang tính thiết kế**; các lỗi nghiêm trọng như đáp án sai hoặc thiếu dữ kiện vẫn phải bị loại bất kể điểm tổng.

Các hạng mục khác còn lại: hoàn thiện OCR cho PDF scan/hình/đồ thị, đăng nhập và phân quyền, lịch sử Quiz, cải thiện giao diện React, xác thực retry 503 và tích hợp nhà cung cấp AI thay thế. **Không tự động chuyển trạng thái sang Tuần 7 khi chưa có xác nhận triển khai.**

---

## 13. Tài liệu tham khảo

- FastAPI: https://fastapi.tiangolo.com/
- SQLAlchemy: https://www.sqlalchemy.org/
- Alembic: https://alembic.sqlalchemy.org/
- PostgreSQL: https://www.postgresql.org/docs/
- RabbitMQ: https://www.rabbitmq.com/docs
- Celery: https://docs.celeryq.dev/
- Docker Compose: https://docs.docker.com/compose/
- Google Gemini API: https://ai.google.dev/gemini-api/docs
- Vite: https://vite.dev/guide/
- React: https://react.dev/
- Locust: https://docs.locust.io/
- Groq API: https://console.groq.com/docs/overview

---

*Project 1 — Nguyễn Văn Sơn — IT1-03-K69 — Đại học Bách khoa Hà Nội*\
*Cập nhật tài liệu đến 20/11/2026; giữ nguyên bằng chứng lịch sử Tuần 5 và bổ sung kết quả Tuần 6 theo mức độ đã nghiệm thu.*
