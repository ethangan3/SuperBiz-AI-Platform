from typing import Annotated

from fastapi import APIRouter, Depends, Request
from sqlalchemy import delete, select
from sqlalchemy.orm import selectinload

from backend.app.core.deps import DbSession, require_permission
from backend.app.core.exceptions import AppException
from backend.app.models import Permission, Role, RolePermission, User
from backend.app.schemas.response import ApiResponse, success_response
from backend.app.schemas.roles import (
    PermissionItem,
    RoleCreateRequest,
    RoleItem,
    RoleUpdateRequest,
)
from backend.app.services.audit import write_audit_log

router = APIRouter(prefix="/roles", tags=["Roles"])
CanManageRoles = Annotated[User, Depends(require_permission("roles:manage"))]


def to_permission_item(permission: Permission) -> PermissionItem:
    return PermissionItem(
        id=permission.id,
        code=permission.code,
        name=permission.name,
        module=permission.module,
        description=permission.description,
    )


def to_role_item(role: Role) -> RoleItem:
    return RoleItem(
        id=role.id,
        code=role.code,
        name=role.name,
        description=role.description,
        permissions=[link.permission.code for link in role.permissions],
    )


async def fetch_role_with_permissions(db: DbSession, role_id: str) -> Role:
    result = await db.execute(
        select(Role)
        .where(Role.id == role_id)
        .options(selectinload(Role.permissions).selectinload(RolePermission.permission))
    )
    role = result.scalar_one_or_none()

    if role is None:
        raise AppException("角色不存在", code=404101, status_code=404)

    return role


async def get_permissions_by_codes(db: DbSession, permission_codes: list[str]) -> list[Permission]:
    if not permission_codes:
        return []

    result = await db.execute(select(Permission).where(Permission.code.in_(permission_codes)))
    permissions = list(result.scalars().all())
    found_codes = {permission.code for permission in permissions}
    missing = sorted(set(permission_codes) - found_codes)

    if missing:
        raise AppException(f"权限不存在: {', '.join(missing)}", code=400201, status_code=400)

    return permissions


async def replace_role_permissions(db: DbSession, role: Role, permissions: list[Permission]) -> None:
    await db.execute(delete(RolePermission).where(RolePermission.role_id == role.id))
    await db.flush()

    for permission in permissions:
        db.add(RolePermission(role_id=role.id, permission_id=permission.id))


@router.get("", response_model=ApiResponse[list[RoleItem]])
async def list_roles(request: Request, db: DbSession, _: CanManageRoles) -> dict:
    result = await db.execute(
        select(Role)
        .options(selectinload(Role.permissions).selectinload(RolePermission.permission))
        .order_by(Role.code)
    )
    roles = [to_role_item(role).model_dump() for role in result.scalars().unique().all()]
    return success_response(roles, request_id=getattr(request.state, "request_id", None))


@router.post("", response_model=ApiResponse[RoleItem])
async def create_role(
    payload: RoleCreateRequest,
    request: Request,
    db: DbSession,
    current_user: CanManageRoles,
) -> dict:
    result = await db.execute(select(Role).where(Role.code == payload.code))
    if result.scalar_one_or_none() is not None:
        raise AppException("角色编码已存在", code=409101, status_code=409)

    permissions = await get_permissions_by_codes(db, payload.permission_codes)
    role = Role(code=payload.code, name=payload.name, description=payload.description)
    db.add(role)
    await db.flush()
    await replace_role_permissions(db, role, permissions)
    await write_audit_log(
        db,
        action="roles.create",
        resource_type="role",
        resource_id=role.id,
        user_id=current_user.id,
        detail={"code": role.code, "permissions": payload.permission_codes},
        ip_address=request.client.host if request.client else None,
    )
    await db.commit()
    role = await fetch_role_with_permissions(db, role.id)
    return success_response(
        to_role_item(role).model_dump(),
        request_id=getattr(request.state, "request_id", None),
    )


@router.patch("/{role_id}", response_model=ApiResponse[RoleItem])
async def update_role(
    role_id: str,
    payload: RoleUpdateRequest,
    request: Request,
    db: DbSession,
    current_user: CanManageRoles,
) -> dict:
    role = await fetch_role_with_permissions(db, role_id)
    update_data = payload.model_dump(exclude_unset=True)

    if "name" in update_data and payload.name is not None:
        role.name = payload.name
    if "description" in update_data:
        role.description = payload.description
    if "permission_codes" in update_data:
        permissions = await get_permissions_by_codes(db, payload.permission_codes or [])
        await replace_role_permissions(db, role, permissions)

    await write_audit_log(
        db,
        action="roles.update",
        resource_type="role",
        resource_id=role.id,
        user_id=current_user.id,
        detail=payload.model_dump(exclude_unset=True),
        ip_address=request.client.host if request.client else None,
    )
    await db.commit()
    role = await fetch_role_with_permissions(db, role.id)
    return success_response(
        to_role_item(role).model_dump(),
        request_id=getattr(request.state, "request_id", None),
    )


@router.get("/permissions", response_model=ApiResponse[list[PermissionItem]])
async def list_permissions(request: Request, db: DbSession, _: CanManageRoles) -> dict:
    result = await db.execute(select(Permission).order_by(Permission.module, Permission.code))
    permissions = [to_permission_item(permission).model_dump() for permission in result.scalars().all()]
    return success_response(permissions, request_id=getattr(request.state, "request_id", None))
