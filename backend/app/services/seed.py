from copy import deepcopy

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.config import get_settings
from backend.app.core.security import hash_password
from backend.app.models import Agent, MCPServer, Permission, Role, RolePermission, User, UserRole

DEFAULT_ROLES = [
    ("system_admin", "系统管理员", "管理用户、角色、模型、工具和系统配置"),
    ("kb_admin", "知识库管理员", "管理知识库、文档和索引任务"),
    ("ops_engineer", "运维工程师", "使用 AIOps、查看告警和调用运维工具"),
    ("normal_user", "普通用户", "使用智能问答和授权知识库"),
]

DEFAULT_PERMISSIONS = [
    ("dashboard:view", "查看工作台", "dashboard"),
    ("users:manage", "管理用户", "system"),
    ("roles:manage", "管理角色", "system"),
    ("knowledge:manage", "管理知识库", "knowledge"),
    ("knowledge:view", "查看知识库", "knowledge"),
    ("chat:use", "使用智能问答", "chat"),
    ("agents:manage", "管理 Agent", "agents"),
    ("agents:run", "运行 Agent", "agents"),
    ("agents:evaluate", "评测 Agent", "agents"),
    ("agents:publish", "发布 Agent", "agents"),
    ("agents:analytics", "查看 Agent 运行分析", "agents"),
    ("aiops:use", "使用 AIOps", "aiops"),
    ("incidents:view", "查看 Incident", "incidents"),
    ("incidents:manage", "管理 Incident", "incidents"),
    ("incidents:diagnose", "运行 Incident 诊断", "incidents"),
    ("incidents:comment", "评论 Incident", "incidents"),
    ("tools:manage", "管理工具", "tools"),
    ("system:view", "查看系统状态", "system"),
    ("tasks:view", "查看任务中心", "tasks"),
    ("audit:view", "查看审计日志", "audit"),
]

ROLE_PERMISSIONS = {
    "system_admin": [code for code, _, _ in DEFAULT_PERMISSIONS],
    "kb_admin": [
        "dashboard:view",
        "knowledge:manage",
        "knowledge:view",
        "chat:use",
        "tasks:view",
    ],
    "ops_engineer": [
        "dashboard:view",
        "knowledge:view",
        "chat:use",
        "agents:run",
        "agents:evaluate",
        "agents:analytics",
        "aiops:use",
        "incidents:view",
        "incidents:manage",
        "incidents:diagnose",
        "incidents:comment",
        "system:view",
        "tasks:view",
    ],
    "normal_user": [
        "dashboard:view",
        "knowledge:view",
        "chat:use",
        "agents:run",
    ],
}

DEFAULT_AGENTS = [
    {
        "code": "knowledge_qa",
        "name": "企业知识问答助手",
        "description": "基于企业知识库进行 RAG 问答，并展示引用来源。",
        "system_prompt": "你是企业知识问答助手。回答必须基于检索到的资料，并清晰标注引用来源。",
        "model_config": {"temperature": 0.2, "stream": True},
    },
    {
        "code": "aiops_assistant",
        "name": "AIOps 智能运维助手",
        "description": "基于日志、指标、告警和知识库证据链生成诊断报告。",
        "system_prompt": "你是 AIOps 智能运维助手。诊断结论必须关联工具查询结果和知识库证据。",
        "model_config": {"temperature": 0.1, "stream": True},
    },
]

DEFAULT_MCP_SERVERS = [
    {
        "name": "local-aiops-mcp",
        "address": "python",
        "transport": "stdio",
        "description": "内置本地 AIOps MCP Server，提供日志、指标和告警查询工具。",
        "connection_config": {
            "args": ["-m", "backend.app.mcp_servers.aiops"],
            "cwd": ".",
        },
    },
    {
        "name": "prometheus-mcp",
        "address": "python",
        "transport": "stdio",
        "description": "本地 Prometheus MCP Server，包装 Prometheus HTTP API。",
        "connection_config": {
            "args": ["-m", "backend.app.mcp_servers.prometheus"],
            "cwd": ".",
            "env": {
                "SUPERBIZ_PROMETHEUS_URL": "http://localhost:9090",
                "SUPERBIZ_PROMETHEUS_TOKEN": "",
                "SUPERBIZ_OBSERVABILITY_DEFAULT_CLUSTER": "local",
                "SUPERBIZ_OBSERVABILITY_DEFAULT_NAMESPACE": "default",
            },
        },
    },
    {
        "name": "loki-mcp",
        "address": "python",
        "transport": "stdio",
        "description": "本地 Loki MCP Server，包装 Loki HTTP API。",
        "connection_config": {
            "args": ["-m", "backend.app.mcp_servers.loki"],
            "cwd": ".",
            "env": {
                "SUPERBIZ_LOKI_URL": "http://localhost:3100",
                "SUPERBIZ_LOKI_TOKEN": "",
                "SUPERBIZ_OBSERVABILITY_DEFAULT_CLUSTER": "local",
                "SUPERBIZ_OBSERVABILITY_DEFAULT_NAMESPACE": "default",
            },
        },
    },
    {
        "name": "alertmanager-mcp",
        "address": "python",
        "transport": "stdio",
        "description": "本地 Alertmanager MCP Server，包装 Alertmanager HTTP API。",
        "connection_config": {
            "args": ["-m", "backend.app.mcp_servers.alertmanager"],
            "cwd": ".",
            "env": {
                "SUPERBIZ_ALERTMANAGER_URL": "http://localhost:9093",
                "SUPERBIZ_ALERTMANAGER_TOKEN": "",
                "SUPERBIZ_OBSERVABILITY_DEFAULT_CLUSTER": "local",
                "SUPERBIZ_OBSERVABILITY_DEFAULT_NAMESPACE": "default",
            },
        },
    },
]


async def seed_initial_data(session: AsyncSession) -> None:
    roles = await seed_roles(session)
    permissions = await seed_permissions(session)
    await seed_role_permissions(session, roles, permissions)
    admin = await seed_default_admin(session)
    await seed_user_role(session, admin, roles["system_admin"])
    await seed_agents(session)
    await seed_mcp_servers(session, admin)
    await session.commit()

    # Keep the scalar role field compatible with the current login response.
    if admin.role != "system_admin":
        admin.role = "system_admin"
        await session.commit()


async def seed_roles(session: AsyncSession) -> dict[str, Role]:
    roles: dict[str, Role] = {}
    for code, name, description in DEFAULT_ROLES:
        result = await session.execute(select(Role).where(Role.code == code))
        role = result.scalar_one_or_none()
        if role is None:
            role = Role(code=code, name=name, description=description)
            session.add(role)
            await session.flush()
        roles[code] = role
    return roles


async def seed_permissions(session: AsyncSession) -> dict[str, Permission]:
    permissions: dict[str, Permission] = {}
    for code, name, module in DEFAULT_PERMISSIONS:
        result = await session.execute(select(Permission).where(Permission.code == code))
        permission = result.scalar_one_or_none()
        if permission is None:
            permission = Permission(code=code, name=name, module=module)
            session.add(permission)
            await session.flush()
        permissions[code] = permission
    return permissions


async def seed_role_permissions(
    session: AsyncSession,
    roles: dict[str, Role],
    permissions: dict[str, Permission],
) -> None:
    for role_code, permission_codes in ROLE_PERMISSIONS.items():
        role = roles[role_code]
        expected_permission_ids = {permissions[permission_code].id for permission_code in permission_codes}
        if expected_permission_ids:
            await session.execute(
                delete(RolePermission).where(
                    RolePermission.role_id == role.id,
                    ~RolePermission.permission_id.in_(expected_permission_ids),
                )
            )

        for permission_code in permission_codes:
            permission = permissions[permission_code]
            result = await session.execute(
                select(RolePermission).where(
                    RolePermission.role_id == role.id,
                    RolePermission.permission_id == permission.id,
                )
            )
            if result.scalar_one_or_none() is None:
                session.add(RolePermission(role_id=role.id, permission_id=permission.id))


async def seed_default_admin(session: AsyncSession) -> User:
    settings = get_settings()
    result = await session.execute(
        select(User).where(User.username == settings.default_admin_username)
    )
    user = result.scalar_one_or_none()
    if user is not None:
        return user

    user = User(
        username=settings.default_admin_username,
        password_hash=hash_password(settings.default_admin_password),
        display_name=settings.default_admin_display_name,
        email=settings.default_admin_email,
        role="system_admin",
        status="active",
    )
    session.add(user)
    await session.flush()
    return user


async def seed_user_role(session: AsyncSession, user: User, role: Role) -> None:
    result = await session.execute(
        select(UserRole).where(UserRole.user_id == user.id, UserRole.role_id == role.id)
    )
    if result.scalar_one_or_none() is None:
        session.add(UserRole(user_id=user.id, role_id=role.id))


async def seed_agents(session: AsyncSession) -> None:
    for item in DEFAULT_AGENTS:
        result = await session.execute(select(Agent).where(Agent.code == item["code"]))
        agent = result.scalar_one_or_none()
        if agent is None:
            session.add(Agent(**item))


def build_default_mcp_servers() -> list[dict]:
    settings = get_settings()
    servers = deepcopy(DEFAULT_MCP_SERVERS)
    common_env = {
        "SUPERBIZ_OBSERVABILITY_DEFAULT_CLUSTER": settings.observability_default_cluster or "local",
        "SUPERBIZ_OBSERVABILITY_DEFAULT_NAMESPACE": settings.observability_default_namespace or "default",
    }
    server_envs = {
        "prometheus-mcp": {
            "SUPERBIZ_PROMETHEUS_URL": settings.prometheus_url or "http://localhost:9090",
            "SUPERBIZ_PROMETHEUS_TOKEN": settings.prometheus_token,
            **common_env,
        },
        "loki-mcp": {
            "SUPERBIZ_LOKI_URL": settings.loki_url or "http://localhost:3100",
            "SUPERBIZ_LOKI_TOKEN": settings.loki_token,
            **common_env,
        },
        "alertmanager-mcp": {
            "SUPERBIZ_ALERTMANAGER_URL": settings.alertmanager_url or "http://localhost:9093",
            "SUPERBIZ_ALERTMANAGER_TOKEN": settings.alertmanager_token,
            **common_env,
        },
    }
    for server in servers:
        env = server_envs.get(server["name"])
        if env is not None:
            server["connection_config"]["env"] = env
    return servers


async def seed_mcp_servers(session: AsyncSession, admin: User) -> None:
    for item in build_default_mcp_servers():
        result = await session.execute(select(MCPServer).where(MCPServer.name == item["name"]))
        server = result.scalar_one_or_none()
        if server is None:
            session.add(MCPServer(**item, created_by=admin.id))
        else:
            server.address = item["address"]
            server.transport = item["transport"]
            server.description = item["description"]
            server.connection_config = item["connection_config"]
