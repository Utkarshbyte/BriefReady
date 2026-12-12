import base64
import hashlib
import os
from datetime import datetime, timedelta, timezone
from typing import Any

import bcrypt
import jwt
from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import Text
from sqlalchemy.types import TypeDecorator

AUTH_COOKIE_NAME = "briefready_session"
JWT_ALGORITHM = "HS256"
_DEV_FALLBACK_SEED = "briefready-local-dev-only-change-in-production"


def _is_production() -> bool:
    return bool(os.getenv("VERCEL") or os.getenv("ENV") == "production")


def _deployment_fallback_seed() -> str:
    # Allows out-of-the-box deployments (e.g. demo previews without manual env setup)
    # to run without crashing while strongly preferring explicit secrets in env.
    entropy = "|".join(
        filter(
            None,
            [
                os.getenv("DATABASE_URL", ""),
                os.getenv("POSTGRES_URL", ""),
                os.getenv("GEMINI_API_KEY", ""),
                _DEV_FALLBACK_SEED,
            ],
        )
    )
    return hashlib.sha256(entropy.encode("utf-8")).hexdigest()


def get_jwt_secret() -> str:
    secret = os.getenv("JWT_SECRET_KEY", "").strip()
    if secret:
        return secret
    return hashlib.sha256(f"jwt:{_deployment_fallback_seed()}".encode("utf-8")).hexdigest()


def get_jwt_expire_minutes() -> int:
    raw = os.getenv("JWT_EXPIRE_MINUTES", "1440").strip()
    try:
        minutes = int(raw)
        return minutes if minutes > 0 else 1440
    except ValueError:
        return 1440


def get_fernet() -> Fernet:
    raw_key = os.getenv("FIELD_ENCRYPTION_KEY", "").strip()
    if raw_key:
        return Fernet(raw_key.encode("utf-8"))
    derived = base64.urlsafe_b64encode(
        hashlib.sha256(f"fernet:{_deployment_fallback_seed()}".encode("utf-8")).digest()
    )
    return Fernet(derived)


def hash_password(password: str) -> str:
    """Hash a plaintext password using bcrypt."""
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    """Verify a plaintext password against a stored bcrypt hash."""
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:
        return False


def create_access_token(user_id: str, email: str) -> str:
    """Issue a signed JWT for an authenticated user."""
    now = datetime.now(timezone.utc)
    payload: dict[str, Any] = {
        "sub": user_id,
        "email": email,
        "iat": now,
        "exp": now + timedelta(minutes=get_jwt_expire_minutes()),
    }
    return jwt.encode(payload, get_jwt_secret(), algorithm=JWT_ALGORITHM)


def decode_access_token(token: str) -> dict[str, Any]:
    """Decode and validate a signed JWT."""
    return jwt.decode(token, get_jwt_secret(), algorithms=[JWT_ALGORITHM])


def encrypt_text(plaintext: str) -> str:
    """Encrypt sensitive string data with authenticated symmetric encryption (Fernet)."""
    return get_fernet().encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt_text(ciphertext: str) -> str:
    """Decrypt and authenticate Fernet ciphertext back into plaintext."""
    return get_fernet().decrypt(ciphertext.encode("utf-8")).decode("utf-8")


def can_decrypt_text(value: str) -> bool:
    """Return True if value is valid Fernet ciphertext for the active key."""
    try:
        decrypt_text(value)
        return True
    except (InvalidToken, ValueError, TypeError):
        return False


class EncryptedText(TypeDecorator):
    """SQLAlchemy column type that transparently encrypts on write and decrypts on read."""

    impl = Text
    cache_ok = True

    def process_bind_param(self, value: str | None, dialect: Any) -> str | None:
        if value is None:
            return None
        return encrypt_text(value)

    def process_result_value(self, value: str | None, dialect: Any) -> str | None:
        if value is None:
            return None
        return decrypt_text(value)
