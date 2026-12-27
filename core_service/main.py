import logging
import os
import uuid
import shutil
from fastapi import FastAPI, Depends, HTTPException, Query, UploadFile, File
from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from shared.auth import (
    create_access_token,
    get_current_user,
    get_optional_user,
    hash_password,
    normalize_email,
    serialize_user,
    validate_full_name,
    validate_password,
    verify_password,
)
from shared.database import get_db
from shared.models import Document, Job, Quiz, Question, User

logger = logging.getLogger(__name__)

app = FastAPI(title="Quiz Core Service")
UPLOAD_DIR = os.getenv("UPLOAD_DIR", "/app/storage/uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)

# Giới hạn dung lượng file: 25MB
MAX_FILE_SIZE = 25 * 1024 * 1024
MAX_FILENAME_LENGTH = 255
_DUMMY_PASSWORD_HASH = hash_password("quizgen-timing-guard-placeholder")


class RegisterRequest(BaseModel):
    full_name: str
    email: str
    password: str


class LoginRequest(BaseModel):
    email: str
    password: str


# =========================================================
# AUTHENTICATION
# =========================================================

@app.post("/api/v1/auth/register", status_code=201)
def register(payload: RegisterRequest, db: Session = Depends(get_db)):
    try:
        full_name = validate_full_name(payload.full_name)
        email = normalize_email(payload.email)
        validate_password(payload.password)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    existing = db.query(User).filter(User.email == email).first()
    if existing:
        raise HTTPException(status_code=409, detail="Email này đã được đăng ký.")

    user = User(
        email=email,
        full_name=full_name,
        password_hash=hash_password(payload.password),
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Email này đã được đăng ký.")
    db.refresh(user)

    token = create_access_token(user.id, user.email, user.full_name)
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": serialize_user(user),
    }


@app.post("/api/v1/auth/login")
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    try:
        email = normalize_email(payload.email)
    except ValueError:
        verify_password(payload.password, _DUMMY_PASSWORD_HASH)
        raise HTTPException(status_code=401, detail="Email hoặc mật khẩu không đúng.")

    user = db.query(User).filter(User.email == email).first()
    target_hash = user.password_hash if user else _DUMMY_PASSWORD_HASH
    password_ok = verify_password(payload.password, target_hash)
    if not user or not password_ok:
        raise HTTPException(status_code=401, detail="Email hoặc mật khẩu không đúng.")

    token = create_access_token(user.id, user.email, user.full_name)
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": serialize_user(user),
    }


@app.get("/api/v1/auth/me")
def get_me(current_user: User = Depends(get_current_user)):
    return serialize_user(current_user)


# =========================================================
# DOCUMENTS
# =========================================================

@app.post("/api/v1/documents/upload")
def upload_document(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User | None = Depends(get_optional_user),
):
    file_path = None
    try:
        safe_filename = os.path.basename((file.filename or "").strip())
        if not safe_filename:
            raise HTTPException(status_code=400, detail="Tên tệp không hợp lệ")
        if len(safe_filename) > MAX_FILENAME_LENGTH:
            raise HTTPException(
                status_code=400,
                detail="Tên tệp không được vượt quá 255 ký tự.",
            )
        file_ext = os.path.splitext(safe_filename)[1].lower()
        if file_ext not in [".pdf", ".docx", ".pptx"]:
            raise HTTPException(status_code=400, detail="Chỉ hỗ trợ .pdf, .docx, .pptx")

        file.file.seek(0, 2)
        file_size = file.file.tell()
        file.file.seek(0)

        # Kiểm tra dung lượng
        if file_size <= 0:
            raise HTTPException(status_code=400, detail="Tệp tải lên đang rỗng")
        if file_size > MAX_FILE_SIZE:
            raise HTTPException(status_code=413, detail="Dung lượng file vượt quá giới hạn 25MB")

        file_id = uuid.uuid4()
        saved_filename = f"{file_id}{file_ext}"
        file_path = os.path.join(UPLOAD_DIR, saved_filename)

        with open(file_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)

        new_doc = Document(
            id=file_id,
            user_id=current_user.id if current_user else None,
            filename=safe_filename,
            file_type=file_ext,
            file_path=file_path,
            file_size=file_size,
            character_count=0,
        )
        db.add(new_doc)
        db.commit()
        db.refresh(new_doc)

        return {"message": "Upload thành công", "document_id": str(new_doc.id)}

    except HTTPException:
        if file_path and os.path.exists(file_path):
            os.remove(file_path)
        raise
    except Exception:
        logger.exception("Unexpected error during document upload")
        db.rollback()
        if file_path and os.path.exists(file_path):
            os.remove(file_path)
        raise HTTPException(
            status_code=500,
            detail="Lỗi hệ thống khi tải tài liệu. Vui lòng thử lại sau.",
        )


@app.get("/api/v1/documents/{document_id}")
def get_document(
    document_id: str,
    db: Session = Depends(get_db),
    current_user: User | None = Depends(get_optional_user),
):
    try:
        doc_uuid = uuid.UUID(document_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="UUID không hợp lệ")

    doc = db.query(Document).filter(Document.id == doc_uuid).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Không tìm thấy tài liệu")
    if doc.user_id is not None and (current_user is None or doc.user_id != current_user.id):
        raise HTTPException(status_code=403, detail="Bạn không có quyền truy cập tài liệu này")

    return {
        "document_id": str(doc.id),
        "filename": doc.filename,
        "file_type": doc.file_type,
        "file_size_bytes": doc.file_size,
    }


# =========================================================
# QUIZZES & USER HISTORY
# =========================================================

@app.get("/api/v1/quizzes")
def list_my_quizzes(
    limit: int = Query(default=30, ge=1, le=100),
    q: str | None = Query(default=None, max_length=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    query = (
        db.query(Quiz, Document, Job)
        .join(Document, Quiz.document_id == Document.id)
        .join(Job, Quiz.job_id == Job.id)
        .filter(Quiz.user_id == current_user.id)
    )
    if q and q.strip():
        keyword = f"%{q.strip()}%"
        query = query.filter(Document.filename.ilike(keyword))

    rows = query.order_by(Quiz.created_at.desc()).limit(limit).all()

    items = [
        {
            "quiz_id": str(quiz.id),
            "job_id": str(quiz.job_id),
            "document_id": str(quiz.document_id),
            "filename": doc.filename,
            "file_type": doc.file_type,
            "question_count": quiz.question_count,
            "difficulty": job.difficulty,
            "provider": job.provider,
            "model_name": job.model_name,
            "focus_topics": job.focus_topics,
            "topic_summary": quiz.topic_summary,
            "created_at": quiz.created_at.isoformat() if quiz.created_at else None,
        }
        for quiz, doc, job in rows
    ]
    return {"items": items, "total": len(items)}


@app.get("/api/v1/quizzes/{quiz_id}")
def get_quiz_result(
    quiz_id: str,
    db: Session = Depends(get_db),
    current_user: User | None = Depends(get_optional_user),
):
    try:
        quiz_uuid = uuid.UUID(quiz_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="UUID không hợp lệ")

    quiz = db.query(Quiz).filter(Quiz.id == quiz_uuid).first()
    if not quiz:
        raise HTTPException(status_code=404, detail="Không tìm thấy Quiz")
    if quiz.user_id is not None and (current_user is None or quiz.user_id != current_user.id):
        raise HTTPException(status_code=403, detail="Bạn không có quyền truy cập bộ câu hỏi này")

    doc = db.query(Document).filter(Document.id == quiz.document_id).first()
    job = db.query(Job).filter(Job.id == quiz.job_id).first()
    questions = (
        db.query(Question)
        .filter(Question.quiz_id == quiz.id)
        .order_by(Question.question_order)
        .all()
    )

    questions_list = [
        {
            "id": q.question_order,
            "question": q.question_text,
            "options": [q.option_a, q.option_b, q.option_c, q.option_d],
            "correct_answer": q.correct_answer,
            "explanation": q.explanation,
        }
        for q in questions
    ]

    return {
        "quiz_id": str(quiz.id),
        "job_id": str(quiz.job_id),
        "document_id": str(quiz.document_id),
        "filename": doc.filename if doc else None,
        "difficulty": job.difficulty if job else None,
        "provider": job.provider if job else None,
        "created_at": quiz.created_at.isoformat() if quiz.created_at else None,
        "topic_summary": quiz.topic_summary,
        "question_count": quiz.question_count,
        "questions": questions_list,
    }


@app.delete("/api/v1/quizzes/{quiz_id}")
def delete_quiz(
    quiz_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        quiz_uuid = uuid.UUID(quiz_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="UUID không hợp lệ")

    quiz = db.query(Quiz).filter(Quiz.id == quiz_uuid).first()
    if not quiz:
        raise HTTPException(status_code=404, detail="Không tìm thấy Quiz")
    if quiz.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Bạn không có quyền xóa bộ câu hỏi này")

    db.delete(quiz)
    db.commit()
    return {"message": "Đã xóa bộ câu hỏi khỏi lịch sử", "quiz_id": str(quiz_uuid)}
