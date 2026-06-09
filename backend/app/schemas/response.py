from typing import Any, Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class ApiResponse(BaseModel, Generic[T]):
    code: int = Field(description="Business response code. 0 means success.")
    message: str
    data: T | None = None
    request_id: str | None = None


def success_response(
    data: Any = None,
    *,
    message: str = "success",
    request_id: str | None = None,
) -> dict[str, Any]:
    return {
        "code": 0,
        "message": message,
        "data": data,
        "request_id": request_id,
    }


def error_response(
    *,
    code: int,
    message: str,
    data: Any = None,
    request_id: str | None = None,
) -> dict[str, Any]:
    return {
        "code": code,
        "message": message,
        "data": data,
        "request_id": request_id,
    }
