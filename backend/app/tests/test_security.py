from datetime import timedelta

import pytest

from backend.app.core.exceptions import AppException
from backend.app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_access_token,
    decode_refresh_token,
    hash_password,
    verify_password,
)


def test_password_hash_round_trip() -> None:
    password_hash = hash_password("Admin@123456")

    assert password_hash != "Admin@123456"
    assert verify_password("Admin@123456", password_hash)
    assert not verify_password("wrong-password", password_hash)


def test_access_and_refresh_tokens_decode_subject() -> None:
    access_token = create_access_token("user-1")
    refresh_token = create_refresh_token("user-1")

    assert decode_access_token(access_token)["sub"] == "user-1"
    assert decode_refresh_token(refresh_token)["sub"] == "user-1"


def test_refresh_decoder_rejects_access_token() -> None:
    access_token = create_access_token("user-1")

    with pytest.raises(AppException) as exc_info:
        decode_refresh_token(access_token)

    assert exc_info.value.code == 401004


def test_expired_token_is_rejected() -> None:
    token = create_access_token("user-1", expires_delta=timedelta(seconds=-1))

    with pytest.raises(AppException) as exc_info:
        decode_access_token(token)

    assert exc_info.value.code == 401002
