from fastapi import APIRouter, Request
from sqlalchemy import select

from backend.app.core.deps import CurrentUser, DbSession
from backend.app.core.exceptions import AppException
from backend.app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_refresh_token,
    verify_password,
)
from backend.app.models.user import User
from backend.app.schemas.auth import LoginRequest, LoginResponse, RefreshTokenRequest, UserProfile
from backend.app.schemas.response import ApiResponse, success_response
from backend.app.services.audit import write_audit_log
from backend.app.services.rbac import get_user_permission_codes, get_user_roles

router = APIRouter(prefix="/auth", tags=["Auth"])


async def to_user_profile(db: DbSession, user: User) -> UserProfile:
    roles = await get_user_roles(db, user)
    permissions = await get_user_permission_codes(db, user)
    return UserProfile(
        id=user.id,
        username=user.username,
        display_name=user.display_name,
        email=user.email,
        department=user.department,
        role=user.role,
        roles=[role.code for role in roles],
        permissions=permissions,
    )


@router.post("/login", response_model=ApiResponse[LoginResponse])
async def login(payload: LoginRequest, request: Request, db: DbSession) -> dict:
    result = await db.execute(select(User).where(User.username == payload.username))
    user = result.scalar_one_or_none()

    if user is None or not verify_password(payload.password, user.password_hash):
        raise AppException("用户名或密码错误", code=401010, status_code=401)

    if user.status != "active":
        raise AppException("用户已被禁用", code=403010, status_code=403)

    data = LoginResponse(
        access_token=create_access_token(user.id),
        refresh_token=create_refresh_token(user.id),
        user=await to_user_profile(db, user),
    )
    await write_audit_log(
        db,
        action="auth.login",
        resource_type="user",
        resource_id=user.id,
        user_id=user.id,
        detail={"username": user.username},
        ip_address=request.client.host if request.client else None,
    )
    await db.commit()
    return success_response(
        data.model_dump(),
        request_id=getattr(request.state, "request_id", None),
    )


@router.get("/me", response_model=ApiResponse[UserProfile])
async def me(request: Request, current_user: CurrentUser, db: DbSession) -> dict:
    return success_response(
        (await to_user_profile(db, current_user)).model_dump(),
        request_id=getattr(request.state, "request_id", None),
    )


@router.post("/logout", response_model=ApiResponse[dict[str, str]])
async def logout(request: Request, current_user: CurrentUser, db: DbSession) -> dict:
    await write_audit_log(
        db,
        action="auth.logout",
        resource_type="user",
        resource_id=current_user.id,
        user_id=current_user.id,
        detail={"username": current_user.username},
        ip_address=request.client.host if request.client else None,
    )
    await db.commit()
    return success_response(
        {"status": "ok"},
        request_id=getattr(request.state, "request_id", None),
    )


@router.post("/refresh", response_model=ApiResponse[LoginResponse])
async def refresh_token(payload: RefreshTokenRequest, request: Request, db: DbSession) -> dict:
    token_payload = decode_refresh_token(payload.refresh_token)
    user_id = token_payload.get("sub")

    if not user_id:
        raise AppException("Invalid token", code=401001, status_code=401)

    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()

    if user is None or user.status != "active":
        raise AppException("User not found or disabled", code=401003, status_code=401)

    data = LoginResponse(
        access_token=create_access_token(user.id),
        refresh_token=create_refresh_token(user.id),
        user=await to_user_profile(db, user),
    )
    return success_response(
        data.model_dump(),
        request_id=getattr(request.state, "request_id", None),
    )
