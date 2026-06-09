from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from backend.app.models import Permission, Role, RolePermission, User, UserRole


async def get_user_roles(session: AsyncSession, user: User) -> list[Role]:
    result = await session.execute(
        select(Role)
        .join(UserRole, UserRole.role_id == Role.id)
        .where(UserRole.user_id == user.id)
        .options(selectinload(Role.permissions).selectinload(RolePermission.permission))
    )
    return list(result.scalars().unique().all())


async def get_user_permission_codes(session: AsyncSession, user: User) -> list[str]:
    roles = await get_user_roles(session, user)
    permission_codes: set[str] = set()

    for role in roles:
        for role_permission in role.permissions:
            permission_codes.add(role_permission.permission.code)

    return sorted(permission_codes)


async def get_all_permissions(session: AsyncSession) -> list[Permission]:
    result = await session.execute(select(Permission).order_by(Permission.module, Permission.code))
    return list(result.scalars().all())
