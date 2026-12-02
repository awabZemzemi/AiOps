"""Environment configuration; never print settings containing credentials."""

from dataclasses import dataclass, field
import os
import re
from uuid import UUID


def database_url() -> str:
    return os.environ.get("AIOPS_DATABASE_URL", "sqlite:///./aiops.db")


@dataclass(frozen=True)
class DevTokenSettings:
    digest: bytes = field(repr=False)
    user_id: UUID

    @classmethod
    def from_env(cls):
        digest = os.environ.get("AIOPS_DEV_TOKEN_SHA256")
        user_id = os.environ.get("AIOPS_DEV_TOKEN_USER_ID")
        if digest is None and user_id is None:
            return None
        if os.environ.get("AIOPS_KUBERNETES_MODE") == "incluster":
            raise ValueError("Development tokens are unavailable in Kubernetes in-cluster mode.")
        if not digest or not user_id:
            raise ValueError("Set both AIOPS_DEV_TOKEN_SHA256 and AIOPS_DEV_TOKEN_USER_ID, or unset both.")
        if re.fullmatch(r"[0-9a-fA-F]{64}", digest) is None:
            raise ValueError("AIOPS_DEV_TOKEN_SHA256 must be a 64-character hexadecimal SHA-256 digest.")
        try:
            subject = UUID(user_id)
        except ValueError:
            raise ValueError("AIOPS_DEV_TOKEN_USER_ID must be an account UUID.") from None
        return cls(bytes.fromhex(digest), subject)


@dataclass(frozen=True)
class AuthSettings:
    secret: str = field(repr=False)
    issuer: str = "aiops-backend"
    audience: str = "aiops-api"
    access_token_minutes: int = 15
    dev_token: DevTokenSettings | None = None

    @classmethod
    def from_env(cls):
        secret = os.environ.get("AIOPS_JWT_SECRET", "")
        if len(secret.encode()) < 32 or not secret.strip():
            raise ValueError("AIOPS_JWT_SECRET must contain at least 32 bytes; generate a random secret.")
        minutes = int(os.environ.get("AIOPS_ACCESS_TOKEN_MINUTES", "15"))
        if not 1 <= minutes <= 60:
            raise ValueError("AIOPS_ACCESS_TOKEN_MINUTES must be between 1 and 60.")
        issuer = os.environ.get("AIOPS_JWT_ISSUER", "aiops-backend").strip()
        audience = os.environ.get("AIOPS_JWT_AUDIENCE", "aiops-api").strip()
        if not issuer or not audience:
            raise ValueError("JWT issuer and audience must not be empty.")
        return cls(secret, issuer, audience, minutes, DevTokenSettings.from_env())
