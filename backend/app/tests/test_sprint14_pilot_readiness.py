from __future__ import annotations

import json

from backend.app.api.chat import build_stream_error_payload, build_stream_payload
from backend.app.core.exceptions import AppException
from backend.app.schemas.pagination import build_page_response, normalize_pagination, page_offset


def test_pagination_metadata_is_consistent() -> None:
    page = build_page_response([{"id": "a"}], total=21, page=2, page_size=10)

    assert page.items == [{"id": "a"}]
    assert page.meta.page == 2
    assert page.meta.page_size == 10
    assert page.meta.total == 21
    assert page.meta.total_pages == 3
    assert page.meta.has_next is True
    assert page.meta.has_previous is True
    assert page.meta.offset == 10


def test_pagination_normalizes_page_size() -> None:
    page, page_size = normalize_pagination(0, 500, max_page_size=100)

    assert page == 1
    assert page_size == 100
    assert page_offset(page, page_size) == 0


def test_chat_stream_payloads_are_json_events() -> None:
    payload = json.loads(build_stream_payload("heartbeat", {"request_id": "req-1"}))

    assert payload["type"] == "heartbeat"
    assert payload["data"]["request_id"] == "req-1"


def test_chat_stream_error_payload_includes_code_and_request_id() -> None:
    error = AppException("Permission denied", code=403001, status_code=403)
    payload = json.loads(build_stream_error_payload(error, request_id="req-2"))

    assert payload["type"] == "error"
    assert payload["data"]["code"] == 403001
    assert payload["data"]["message"] == "Permission denied"
    assert payload["data"]["request_id"] == "req-2"
