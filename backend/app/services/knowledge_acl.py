from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.exceptions import AppException
from backend.app.models import KnowledgeBase, KnowledgeBasePermission, User, UserRole
from backend.app.services.rbac import get_user_permission_codes


EDIT_LEVELS = {"editor", "owner"}
ACCESS_LEVEL_RANK = {"viewer": 1, "editor": 2, "owner": 3}


async def get_user_role_ids(db: AsyncSession, user: User) -> list[str]:
    result = await db.execute(select(UserRole.role_id).where(UserRole.user_id == user.id))
    return list(result.scalars().all())


def build_subject_conditions(user: User, role_ids: list[str]):
    conditions = [
        (KnowledgeBasePermission.subject_type == "user") & (KnowledgeBasePermission.subject_id == user.id)
    ]
    if role_ids:
        conditions.append((KnowledgeBasePermission.subject_type == "role") & (KnowledgeBasePermission.subject_id.in_(role_ids)))
    if user.department:
        conditions.append(
            (KnowledgeBasePermission.subject_type == "department")
            & (KnowledgeBasePermission.subject_id == user.department)
        )
    return conditions


async def get_accessible_knowledge_base_ids(db: AsyncSession, user: User) -> set[str] | None:
    permission_codes = await get_user_permission_codes(db, user)
    if "knowledge:manage" in permission_codes:
        return None

    role_ids = await get_user_role_ids(db, user)
    permission_conditions = build_subject_conditions(user, role_ids)

    kb_ids: set[str] = set()
    result = await db.execute(
        select(KnowledgeBase.id).where(
            or_(
                KnowledgeBase.owner_id == user.id,
                KnowledgeBase.visibility.in_(["team", "public"]),
            )
        )
    )
    kb_ids.update(result.scalars().all())

    permission_result = await db.execute(
        select(KnowledgeBasePermission.knowledge_base_id).where(or_(*permission_conditions))
    )
    kb_ids.update(permission_result.scalars().all())

    return kb_ids


def max_access_level(levels: list[str]) -> str | None:
    if not levels:
        return None
    return max(levels, key=lambda item: ACCESS_LEVEL_RANK.get(item, 0))


async def get_effective_knowledge_base_access(
    db: AsyncSession,
    user: User,
    knowledge_base: KnowledgeBase,
) -> str | None:
    permission_codes = await get_user_permission_codes(db, user)
    if "knowledge:manage" in permission_codes or knowledge_base.owner_id == user.id:
        return "owner"

    levels: list[str] = []
    if knowledge_base.visibility in {"team", "public"}:
        levels.append("viewer")

    role_ids = await get_user_role_ids(db, user)
    conditions = build_subject_conditions(user, role_ids)
    result = await db.execute(
        select(KnowledgeBasePermission.access_level).where(
            KnowledgeBasePermission.knowledge_base_id == knowledge_base.id,
            or_(*conditions),
        )
    )
    levels.extend(result.scalars().all())
    return max_access_level(levels)


async def can_view_knowledge_base(db: AsyncSession, user: User, knowledge_base_id: str) -> bool:
    accessible_ids = await get_accessible_knowledge_base_ids(db, user)
    return accessible_ids is None or knowledge_base_id in accessible_ids


async def ensure_can_view_knowledge_base(db: AsyncSession, user: User, knowledge_base_id: str) -> None:
    if not await can_view_knowledge_base(db, user, knowledge_base_id):
        raise AppException("没有访问该知识库的权限", code=403301, status_code=403)


async def can_edit_knowledge_base(db: AsyncSession, user: User, knowledge_base: KnowledgeBase) -> bool:
    access_level = await get_effective_knowledge_base_access(db, user, knowledge_base)
    return access_level in EDIT_LEVELS


async def ensure_can_edit_knowledge_base(db: AsyncSession, user: User, knowledge_base: KnowledgeBase) -> None:
    if not await can_edit_knowledge_base(db, user, knowledge_base):
        raise AppException("没有编辑该知识库的权限", code=403302, status_code=403)


async def can_manage_knowledge_base_permissions(
    db: AsyncSession,
    user: User,
    knowledge_base: KnowledgeBase,
) -> bool:
    access_level = await get_effective_knowledge_base_access(db, user, knowledge_base)
    return access_level == "owner"


async def ensure_can_manage_knowledge_base_permissions(
    db: AsyncSession,
    user: User,
    knowledge_base: KnowledgeBase,
) -> None:
    if not await can_manage_knowledge_base_permissions(db, user, knowledge_base):
        raise AppException("没有管理该知识库权限的权限", code=403303, status_code=403)
