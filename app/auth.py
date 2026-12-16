import hashlib
import hmac
import os
import secrets
from typing import Optional

from fastapi import Depends, HTTPException, Request
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import AdminUser

ADMIN_SESSION_COOKIE = "sfy_admin_session"
SESSION_MAX_AGE_SECONDS = 60 * 60 * 24 * 14  # 14 days persistent login

# Secret key for signing admin cookies (set SECRET_KEY env var on Render for persistence across deploys)
_SECRET_KEY = os.environ.get("SECRET_KEY", "salem-fellowship-youth-secret-santa-2026-key")
_serializer = URLSafeTimedSerializer(_SECRET_KEY, salt="sfy-admin-auth")

DEFAULT_ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "admin").strip()
DEFAULT_ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "SalemYouth@2026")


def hash_password(password: str, salt: Optional[str] = None) -> str:
    use_salt = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), use_salt.encode("utf-8"), 120_000)
    return f"{use_salt}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        salt, expected_hex = stored_hash.split("$", 1)
    except ValueError:
        return False
    candidate = hash_password(password, salt=salt)
    return hmac.compare_digest(candidate, stored_hash)


def create_admin_session_token(admin_id: int, username: str) -> str:
    return _serializer.dumps({"uid": admin_id, "u": username})


def decode_admin_session_token(token: str) -> Optional[dict]:
    if not token:
        return None
    try:
        return _serializer.loads(token, max_age=SESSION_MAX_AGE_SECONDS)
    except (BadSignature, SignatureExpired):
        return None


def ensure_default_admin(db: Session) -> AdminUser:
    existing = db.query(AdminUser).filter(AdminUser.username == DEFAULT_ADMIN_USERNAME).first()
    if existing:
        return existing
    if db.query(AdminUser).count() > 0:
        return db.query(AdminUser).first()
    admin = AdminUser(
        username=DEFAULT_ADMIN_USERNAME,
        password_hash=hash_password(DEFAULT_ADMIN_PASSWORD),
    )
    db.add(admin)
    db.commit()
    db.refresh(admin)
    return admin


def get_current_admin_optional(request: Request, db: Session = Depends(get_db)) -> Optional[AdminUser]:
    token = request.cookies.get(ADMIN_SESSION_COOKIE)
    data = decode_admin_session_token(token) if token else None
    if not data:
        return None
    return db.query(AdminUser).filter(AdminUser.id == data.get("uid")).first()


def require_admin(request: Request, db: Session = Depends(get_db)) -> AdminUser:
    admin = get_current_admin_optional(request, db)
    if not admin:
        raise HTTPException(
            status_code=401,
            detail="Admin login required. Only the Salem Fellowship Youth Admin can perform this action.",
        )
    return admin
