from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, Header
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.database import get_db
from backend.app.core.exceptions import AppException
from backend.app.core.security import decode_access_token
from backend.app.models.user import User
from backend.app.services.rbac import get_user_permission_codes

DbSession = Annotated[AsyncSession, Depends(get_db)]


async def get_current_user(
    db: DbSession,
    authorization: Annotated[str | None, Header()] = None,
) -> User:
    if not authorization or not authorization.startswith("Bearer "):
        raise AppException("Not authenticated", code=401000, status_code=401)

    token = authorization.removeprefix("Bearer ").strip()
    payload = decode_access_token(token)
    user_id = payload.get("sub")

    if not user_id:
        raise AppException("Invalid token", code=401001, status_code=401)

    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()

    if user is None or user.status != "active":
        raise AppException("User not found or disabled", code=401003, status_code=401)

    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_permission(permission_code: str) -> Callable:
    async def dependency(
        db: DbSession,
        current_user: CurrentUser,
    ) -> User:
        permission_codes = await get_user_permission_codes(db, current_user)

        if permission_code not in permission_codes:
            raise AppException("Permission denied", code=403001, status_code=403)

        return current_user

    return dependency
