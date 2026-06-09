from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response

from backend.app.api.agents import router as agents_router
from backend.app.api.agent_tasks import router as agent_tasks_router
from backend.app.api.aiops import router as aiops_router
from backend.app.api.auth import router as auth_router
from backend.app.api.chat import router as chat_router
from backend.app.api.context import router as context_router
from backend.app.api.incidents import router as incidents_router
from backend.app.api.knowledge import router as knowledge_router
from backend.app.api.memory import router as memory_router
from backend.app.api.mcp import router as mcp_router
from backend.app.api.roles import router as roles_router
from backend.app.api.system import router as system_router
from backend.app.api.tasks import router as tasks_router
from backend.app.api.users import router as users_router
from backend.app.core.config import get_settings
from backend.app.core.database import seed_db
from backend.app.core.deps import DbSession
from backend.app.core.exceptions import register_exception_handlers
from backend.app.core.logging import RequestContextMiddleware, configure_logging
from backend.app.core.metrics import CONTENT_TYPE_LATEST, render_prometheus_metrics
from backend.app.core.tracing import configure_tracing
from backend.app.schemas.response import ApiResponse, success_response


settings = get_settings()
configure_logging(settings)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await seed_db()
    yield


def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.app_name,
        debug=settings.debug,
        lifespan=lifespan,
    )

    app.add_middleware(RequestContextMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    register_exception_handlers(app)
    configure_tracing(app, settings)
    app.include_router(agents_router, prefix=settings.api_prefix)
    app.include_router(agent_tasks_router, prefix=settings.api_prefix)
    app.include_router(aiops_router, prefix=settings.api_prefix)
    app.include_router(incidents_router, prefix=settings.api_prefix)
    app.include_router(auth_router, prefix=settings.api_prefix)
    app.include_router(users_router, prefix=settings.api_prefix)
    app.include_router(roles_router, prefix=settings.api_prefix)
    app.include_router(knowledge_router, prefix=settings.api_prefix)
    app.include_router(chat_router, prefix=settings.api_prefix)
    app.include_router(context_router, prefix=settings.api_prefix)
    app.include_router(memory_router, prefix=settings.api_prefix)
    app.include_router(mcp_router, prefix=settings.api_prefix)
    app.include_router(tasks_router, prefix=settings.api_prefix)
    app.include_router(system_router, prefix=settings.api_prefix)

    @app.get("/health", response_model=ApiResponse[dict[str, str]])
    async def health(request: Request) -> dict:
        return success_response(
            {
                "status": "ok",
                "service": "superbiz-backend",
                "environment": settings.app_env,
            },
            request_id=getattr(request.state, "request_id", None),
        )

    @app.get("/metrics")
    async def metrics(db: DbSession) -> Response:
        return Response(
            content=await render_prometheus_metrics(db),
            media_type=CONTENT_TYPE_LATEST,
        )

    return app


app = create_app()
