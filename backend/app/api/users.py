from typing import Annotated

from fastapi import APIRouter, Depends, Request
from sqlalchemy import delete, select
from sqlalchemy.orm import selectinload

from backend.app.core.deps import DbSession, require_permission
from backend.app.core.exceptions import AppException
from backend.app.core.security import hash_password
from backend.app.models import Role, User, UserRole
from backend.app.schemas.response import ApiResponse, success_response
from backend.app.schemas.users import (
    PasswordResetRequest,
    UserCreateRequest,
    UserListItem,
    UserUpdateRequest,
)
from backend.app.services.audit import write_audit_log

router = APIRouter(prefix="/users", tags=["Users"])
CanManageUsers = Annotated[User, Depends(require_permission("users:manage"))]


def to_user_item(user: User) -> UserListItem:
    roles = [link.role.code for link in user.role_links]
    return UserListItem(
        id=user.id,
        username=user.username,
        display_name=user.display_name,
        email=user.email,
        department=user.department,
        status=user.status,
        role=user.role,
        roles=roles,
    )


async def get_roles_by_codes(db: DbSession, role_codes: list[str]) -> list[Role]:
    result = await db.execute(select(Role).where(Role.code.in_(role_codes)))
    roles = list(result.scalars().all())
    found_codes = {role.code for role in roles}
    missing = sorted(set(role_codes) - found_codes)

    if missing:
        raise AppException(f"角色不存在: {', '.join(missing)}", code=400101, status_code=400)

    return roles


async def replace_user_roles(db: DbSession, user: User, roles: list[Role]) -> None:
    await db.execute(delete(UserRole).where(UserRole.user_id == user.id))
    await db.flush()

    for role in roles:
        db.add(UserRole(user_id=user.id, role_id=role.id))

    if roles:
        user.role = roles[0].code


async def fetch_user_with_roles(db: DbSession, user_id: str) -> User:
    result = await db.execute(
        select(User)
        .where(User.id == user_id)
        .options(selectinload(User.role_links).selectinload(UserRole.role))
    )
    user = result.scalar_one_or_none()

    if user is None:
        raise AppException("用户不存在", code=404001, status_code=404)

    return user


@router.get("", response_model=ApiResponse[list[UserListItem]])
async def list_users(request: Request, db: DbSession, _: CanManageUsers) -> dict:
    result = await db.execute(
        select(User).options(selectinload(User.role_links).selectinload(UserRole.role)).order_by(User.username)
    )
    users = [to_user_item(user).model_dump() for user in result.scalars().unique().all()]
    return success_response(users, request_id=getattr(request.state, "request_id", None))


@router.post("", response_model=ApiResponse[UserListItem])
async def create_user(
    payload: UserCreateRequest,
    request: Request,
    db: DbSession,
    current_user: CanManageUsers,
) -> dict:
    result = await db.execute(select(User).where(User.username == payload.username))
    if result.scalar_one_or_none() is not None:
        raise AppException("用户名已存在", code=409001, status_code=409)

    roles = await get_roles_by_codes(db, payload.role_codes)
    user = User(
        username=payload.username,
        password_hash=hash_password(payload.password),
        display_name=payload.display_name,
        email=payload.email,
        department=payload.department,
        role=roles[0].code if roles else "normal_user",
        status="active",
    )
    db.add(user)
    await db.flush()
    await replace_user_roles(db, user, roles)
    await write_audit_log(
        db,
        action="users.create",
        resource_type="user",
        resource_id=user.id,
        user_id=current_user.id,
        detail={"username": user.username},
        ip_address=request.client.host if request.client else None,
    )
    await db.commit()
    user = await fetch_user_with_roles(db, user.id)
    return success_response(
        to_user_item(user).model_dump(),
        request_id=getattr(request.state, "request_id", None),
    )


@router.patch("/{user_id}", response_model=ApiResponse[UserListItem])
async def update_user(
    user_id: str,
    payload: UserUpdateRequest,
    request: Request,
    db: DbSession,
    current_user: CanManageUsers,
) -> dict:
    result = await db.execute(
        select(User)
        .where(User.id == user_id)
        .options(selectinload(User.role_links).selectinload(UserRole.role))
    )
    user = result.scalar_one_or_none()

    if user is None:
        raise AppException("用户不存在", code=404001, status_code=404)

    update_data = payload.model_dump(exclude_unset=True)

    if "display_name" in update_data and payload.display_name is not None:
        user.display_name = payload.display_name
    if "email" in update_data:
        user.email = payload.email
    if "department" in update_data:
        user.department = payload.department
    if "status" in update_data and payload.status is not None:
        user.status = payload.status
    if "role_codes" in update_data:
        roles = await get_roles_by_codes(db, payload.role_codes or [])
        await replace_user_roles(db, user, roles)

    await write_audit_log(
        db,
        action="users.update",
        resource_type="user",
        resource_id=user.id,
        user_id=current_user.id,
        detail=payload.model_dump(exclude_unset=True),
        ip_address=request.client.host if request.client else None,
    )
    await db.commit()
    user = await fetch_user_with_roles(db, user.id)
    return success_response(
        to_user_item(user).model_dump(),
        request_id=getattr(request.state, "request_id", None),
    )


@router.post("/{user_id}/reset-password", response_model=ApiResponse[dict[str, str]])
async def reset_password(
    user_id: str,
    payload: PasswordResetRequest,
    request: Request,
    db: DbSession,
    current_user: CanManageUsers,
) -> dict:
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()

    if user is None:
        raise AppException("用户不存在", code=404001, status_code=404)

    user.password_hash = hash_password(payload.password)
    await write_audit_log(
        db,
        action="users.reset_password",
        resource_type="user",
        resource_id=user.id,
        user_id=current_user.id,
        detail={"username": user.username},
        ip_address=request.client.host if request.client else None,
    )
    await db.commit()
    return success_response({"status": "ok"}, request_id=getattr(request.state, "request_id", None))
