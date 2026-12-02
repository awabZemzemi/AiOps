"""Argon2id passwords, short-lived JWTs, and local development tokens."""

from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import re
from uuid import UUID

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError
import jwt

from .config import AuthSettings

ALGORITHM = "HS256"
password_hasher = PasswordHasher(type=Type.ID)


def hash_password(password: str) -> str:
    return password_hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return password_hasher.verify(password_hash, password)
    except (VerificationError, InvalidHashError):
        return False


def create_token(user_id: UUID, settings: AuthSettings) -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode({
        "sub": str(user_id), "iat": now, "nbf": now,
        "exp": now + timedelta(minutes=settings.access_token_minutes),
        "iss": settings.issuer, "aud": settings.audience,
    }, settings.secret, algorithm=ALGORITHM)


def token_subject(token: str, settings: AuthSettings) -> UUID:
    if token.startswith("aiops_dev_"):
        dev_token = settings.dev_token
        if dev_token is None or re.fullmatch(r"aiops_dev_[A-Za-z0-9_-]{43}", token) is None:
            raise ValueError("Invalid development token.")
        digest = hashlib.sha256(token.encode("ascii")).digest()
        if not hmac.compare_digest(digest, dev_token.digest):
            raise ValueError("Invalid development token.")
        return dev_token.user_id

    claims = jwt.decode(token, settings.secret, algorithms=[ALGORITHM],
                        issuer=settings.issuer, audience=settings.audience,
                        options={"require": ["sub", "exp", "iat", "nbf", "iss", "aud"]})
    return UUID(claims["sub"])
