"""Standalone Authentication & JWT Security using PostgreSQL credentials."""
from datetime import datetime, timedelta, timezone
import hashlib
import secrets
import jwt

from app.core.config import get_settings
from app.core.errors import AppError


def hash_password(password: str) -> str:
    """Hash password using PBKDF2-HMAC-SHA256 with a unique salt."""
    salt = secrets.token_hex(16)
    hashed = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 100000).hex()
    return f"{salt}${hashed}"


def verify_password(password: str, hashed: str) -> bool:
    """Verify password against salt$hash string."""
    try:
        salt, expected_hash = hashed.split("$", 1)
        actual_hash = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 100000).hex()
        return secrets.compare_digest(expected_hash, actual_hash)
    except Exception:
        return False


def create_access_token(sub: str, email: str, role: str, expires_delta: timedelta | None = None) -> str:
    """Create a signed JWT token."""
    s = get_settings()
    now = datetime.now(timezone.utc)
    exp = now + (expires_delta or timedelta(days=7))
    payload = {
        "sub": sub,
        "email": email,
        "role": role,
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
        "aud": "authenticated",
    }
    return jwt.encode(payload, s.effective_jwt_secret, algorithm="HS256")


def verify_token(token: str) -> dict:
    """Verify and decode a JWT token."""
    s = get_settings()
    secret = s.effective_jwt_secret
    try:
        claims = jwt.decode(token, secret, algorithms=["HS256"], options={"verify_aud": False})
    except jwt.ExpiredSignatureError:
        raise AppError(401, "token_expired", "Session expired") from None
    except jwt.PyJWTError:
        raise AppError(401, "invalid_token", "Invalid token") from None

    if not claims.get("sub"):
        raise AppError(401, "invalid_token", "Token has no subject")
    return claims
