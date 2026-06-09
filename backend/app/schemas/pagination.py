from __future__ import annotations

from math import ceil
from typing import Any, Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class PageMeta(BaseModel):
    """Pagination metadata returned with paged list responses."""

    page: int = Field(ge=1)
    page_size: int = Field(ge=1)
    total: int = Field(ge=0)
    total_pages: int = Field(ge=0)
    has_next: bool
    has_previous: bool
    offset: int = Field(ge=0)
    limit: int = Field(ge=1)


class PageResponse(BaseModel, Generic[T]):
    """Generic page envelope used inside ApiResponse.data."""

    items: list[T]
    meta: PageMeta


def normalize_pagination(page: int, page_size: int, *, max_page_size: int = 100) -> tuple[int, int]:
    """Clamp page and page_size to safe values for list endpoints."""
    normalized_page = max(1, page)
    normalized_size = min(max(1, page_size), max_page_size)
    return normalized_page, normalized_size


def page_offset(page: int, page_size: int) -> int:
    """Return the SQL offset for a normalized page request."""
    return (page - 1) * page_size


def build_page_response(items: list[Any], *, total: int, page: int, page_size: int) -> PageResponse[Any]:
    """Build a PageResponse with consistent metadata."""
    total_pages = ceil(total / page_size) if total else 0
    offset = page_offset(page, page_size)
    return PageResponse(
        items=items,
        meta=PageMeta(
            page=page,
            page_size=page_size,
            total=total,
            total_pages=total_pages,
            has_next=page < total_pages,
            has_previous=page > 1 and total_pages > 0,
            offset=offset,
            limit=page_size,
        ),
    )
