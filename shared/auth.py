"""Lightweight password hashing (PBKDF2-SHA256) and HS256 JWT auth helpers."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import time
import uuid

from fastapi import Depends, Header, HTTPException
from sqlalchemy.orm import Session

from shared.database import get_db
from shared.models import User

PBKDF2_ITERATIONS = 200_000
TOKEN_EXPIRE_SECONDS = 7 * 24 * 3600  # 7 days
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _signing_secret() -> bytes:
    configured = (os.getenv("AUTH_SECRET_KEY") or "").strip()
    if configured:
        return configured.encode("utf-8")
    # Deterministic fallback across services sharing the same DB credentials.
    fallback = (
        os.getenv("DATABASE_URL")
        or os.getenv("POSTGRES_PASSWORD")
        or "quizgen-dev-local-secret"
    )
    return hashlib.sha256(f"quizgen-jwt::{fallback}".encode("utf-8")).digest()


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(encoded: str) -> bytes:
    padding = "=" * (-len(encoded) % 4)
    return base64.urlsafe_b64decode(encoded + padding)


def normalize_email(email: str) -> str:
    value = (email or "").strip().lower()
    if not value or len(value) > 255 or not EMAIL_PATTERN.match(value):
        raise ValueError("Email không hợp lệ.")
    return value


def validate_full_name(full_name: str) -> str:
    value = " ".join((full_name or "").split())
    if len(value) < 2 or len(value) > 120:
        raise ValueError("Họ tên cần từ 2 đến 120 ký tự.")
    return value


def validate_password(password: str) -> str:
    if not isinstance(password, str) or len(password) < 6 or len(password) > 128:
        raise ValueError("Mật khẩu cần từ 6 đến 128 ký tự.")
    return password


def hash_password(password: str) -> str:
    validate_password(password)
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        PBKDF2_ITERATIONS,
    )
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    if not isinstance(password, str) or not isinstance(stored_hash, str):
        return False
    parts = stored_hash.split("$")
    if len(parts) != 4 or parts[0] != "pbkdf2_sha256":
        return False
    try:
        iterations = int(parts[1])
        salt = bytes.fromhex(parts[2])
        expected = bytes.fromhex(parts[3])
    except ValueError:
        return False
    candidate = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        iterations,
    )
    return hmac.compare_digest(candidate, expected)


def create_access_token(
    user_id: uuid.UUID | str,
    email: str,
    full_name: str,
    expires_seconds: int = TOKEN_EXPIRE_SECONDS,
) -> str:
    now = int(time.time())
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": str(user_id),
        "email": email,
        "name": full_name,
        "iat": now,
        "exp": now + expires_seconds,
    }
    header_b64 = _b64url_encode(
        json.dumps(header, separators=(",", ":"), sort_keys=True).encode("utf-8")
    )
    payload_b64 = _b64url_encode(
        json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    )
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    signature = hmac.new(_signing_secret(), signing_input, hashlib.sha256).digest()
    return f"{header_b64}.{payload_b64}.{_b64url_encode(signature)}"


def decode_access_token(token: str) -> dict:
    if not isinstance(token, str) or token.count(".") != 2:
        raise ValueError("Token không hợp lệ.")
    header_b64, payload_b64, sig_b64 = token.split(".")
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    expected_sig = hmac.new(_signing_secret(), signing_input, hashlib.sha256).digest()
    try:
        actual_sig = _b64url_decode(sig_b64)
        header = json.loads(_b64url_decode(header_b64).decode("utf-8"))
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except Exception as exc:
        raise ValueError("Token không hợp lệ.") from exc
    if not hmac.compare_digest(actual_sig, expected_sig):
        raise ValueError("Chữ ký token không hợp lệ.")
    if header.get("alg") != "HS256" or not isinstance(payload, dict):
        raise ValueError("Token không hợp lệ.")
    exp = payload.get("exp")
    if not isinstance(exp, (int, float)) or exp < time.time():
        raise ValueError("Phiên đăng nhập đã hết hạn.")
    return payload


def serialize_user(user: User) -> dict:
    return {
        "id": str(user.id),
        "email": user.email,
        "full_name": user.full_name,
        "created_at": user.created_at.isoformat() if user.created_at else None,
    }


def get_optional_user(
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> User | None:
    if not authorization or not authorization.strip():
        return None
    scheme, _, token = authorization.strip().partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise HTTPException(
            status_code=401,
            detail="Header xác thực không hợp lệ.",
        )
    try:
        payload = decode_access_token(token.strip())
        user_uuid = uuid.UUID(str(payload.get("sub")))
    except (ValueError, TypeError):
        raise HTTPException(
            status_code=401,
            detail="Phiên đăng nhập đã hết hạn hoặc không hợp lệ.",
        )
    user = db.query(User).filter(User.id == user_uuid).first()
    if not user:
        raise HTTPException(
            status_code=401,
            detail="Tài khoản không tồn tại hoặc đã bị xóa.",
        )
    return user


def get_current_user(
    user: User | None = Depends(get_optional_user),
) -> User:
    if user is None:
        raise HTTPException(
            status_code=401,
            detail="Vui lòng đăng nhập để sử dụng tính năng này.",
        )
    return user
