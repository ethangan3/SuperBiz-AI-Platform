import base64
import hashlib
import hmac
import json
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any

from backend.app.core.config import get_settings
from backend.app.core.exceptions import AppException

HASH_ALGORITHM = "pbkdf2_sha256"
HASH_ITERATIONS = 260_000


def _base64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _base64url_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(f"{data}{padding}".encode("ascii"))


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        HASH_ITERATIONS,
    )
    return f"{HASH_ALGORITHM}${HASH_ITERATIONS}${salt}${digest.hex()}"


def verify_password(password: str, password_hash: str) -> bool:
    try:
        algorithm, iterations, salt, expected_digest = password_hash.split("$", 3)
    except ValueError:
        return False

    if algorithm != HASH_ALGORITHM:
        return False

    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        int(iterations),
    ).hex()
    return hmac.compare_digest(digest, expected_digest)


def create_token(
    subject: str,
    *,
    token_type: str,
    expires_delta: timedelta,
) -> str:
    settings = get_settings()
    expire_at = datetime.now(UTC) + expires_delta
    payload = {
        "sub": subject,
        "typ": token_type,
        "exp": int(expire_at.timestamp()),
        "iat": int(datetime.now(UTC).timestamp()),
    }
    payload_part = _base64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signature = hmac.new(
        settings.secret_key.encode("utf-8"),
        payload_part.encode("ascii"),
        hashlib.sha256,
    ).digest()
    return f"{payload_part}.{_base64url_encode(signature)}"


def create_access_token(subject: str, expires_delta: timedelta | None = None) -> str:
    settings = get_settings()
    return create_token(
        subject,
        token_type="access",
        expires_delta=expires_delta or timedelta(minutes=settings.access_token_expire_minutes),
    )


def create_refresh_token(subject: str, expires_delta: timedelta | None = None) -> str:
    settings = get_settings()
    return create_token(
        subject,
        token_type="refresh",
        expires_delta=expires_delta or timedelta(days=settings.refresh_token_expire_days),
    )


def decode_token(token: str, *, token_type: str | None = None) -> dict[str, Any]:
    settings = get_settings()

    try:
        payload_part, signature_part = token.split(".", 1)
    except ValueError as exc:
        raise AppException("Invalid token", code=401001, status_code=401) from exc

    expected_signature = hmac.new(
        settings.secret_key.encode("utf-8"),
        payload_part.encode("ascii"),
        hashlib.sha256,
    ).digest()

    if not hmac.compare_digest(_base64url_encode(expected_signature), signature_part):
        raise AppException("Invalid token", code=401001, status_code=401)

    payload = json.loads(_base64url_decode(payload_part))
    expires_at = int(payload.get("exp", 0))

    if expires_at < int(datetime.now(UTC).timestamp()):
        raise AppException("Token expired", code=401002, status_code=401)

    if token_type is not None and payload.get("typ") != token_type:
        raise AppException("Invalid token type", code=401004, status_code=401)

    return payload


def decode_access_token(token: str) -> dict[str, Any]:
    return decode_token(token, token_type="access")


def decode_refresh_token(token: str) -> dict[str, Any]:
    return decode_token(token, token_type="refresh")
