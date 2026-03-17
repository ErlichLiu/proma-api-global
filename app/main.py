from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.core.logger import logger, setup_logging
from app.middleware.logging import LoggingMiddleware

# Initialize logging first
setup_logging()

logger.info("Starting Proma API server...")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan handler for startup and shutdown events."""
    # Startup
    logger.info("Application startup complete")
    yield
    # Shutdown
    logger.info("Application shutting down...")
    # Close httpx clients to release connections
    from app.core.http_client import close_upstream_clients
    from app.services.groq_asr import close_http_client

    await close_upstream_clients()
    await close_http_client()
    logger.info("HTTP clients closed")


app = FastAPI(
    title="Proma API",
    description="AI Chat Application API",
    version="1.0.0",
    docs_url="/api/docs" if settings.DEBUG else None,
    redoc_url="/api/redoc" if settings.DEBUG else None,
    openapi_url="/api/openapi.json" if settings.DEBUG else None,
    lifespan=lifespan,
)

# Logging middleware (must be added first to wrap all requests)
app.add_middleware(LoggingMiddleware)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Configure for production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
async def health_check():
    """Health check endpoint"""
    return {"status": "ok", "version": "1.0.0"}


# Import routers
from app.routers import (
    api_keys,
    auth,
    changelogs,
    chat,
    completions,
    conversations,
    event_logging,
    me,
    messages,
    models,
    multimodal_models,
    oss,
    payment,
    pinned_folders,
    prompts,
    releases,
    speech,
    subscription,
    tips,
    tools,
    updates,
    users,
    v1_agent_models,
    v1_models,
)
from app.routers.admin import (
    changelogs as admin_changelogs,
)
from app.routers.admin import (
    models as admin_models,
)
from app.routers.admin import (
    multimodal_models as admin_multimodal_models,
)
from app.routers.admin import (
    prompts as admin_prompts,
)
from app.routers.admin import (
    providers as admin_providers,
)
from app.routers.admin import (
    subscription as admin_subscription,
)
from app.routers.admin import (
    usage as admin_usage,
)
from app.routers.admin import (
    users as admin_users,
)

# Include routers
app.include_router(auth.router, prefix="/api/v1/auth", tags=["auth"])
app.include_router(api_keys.router, prefix="/api/v1/api-keys", tags=["api-keys"])
app.include_router(event_logging.router, prefix="/api/event_logging", tags=["event-logging"])

# Anthropic-compatible API
app.include_router(messages.router, prefix="/v1/messages", tags=["messages"])

# OpenAI-compatible API
app.include_router(completions.router, prefix="/v1/chat/completions", tags=["completions"])
app.include_router(v1_models.router, prefix="/v1/models", tags=["v1-models"])
app.include_router(v1_agent_models.router, prefix="/v1/agent_models", tags=["v1-agent-models"])
app.include_router(chat.router, prefix="/api/v1", tags=["chat"])
app.include_router(conversations.router, prefix="/api/v1/conversations", tags=["conversations"])
app.include_router(models.router, prefix="/api/v1/models", tags=["models"])
app.include_router(prompts.router, prefix="/api/v1/prompts", tags=["prompts"])
app.include_router(users.router, prefix="/api/v1/user", tags=["user"])
app.include_router(oss.router, prefix="/api/v1/oss", tags=["oss"])
app.include_router(me.router, prefix="/api/v1/me", tags=["me"])
app.include_router(changelogs.router, prefix="/api/v1/changelogs", tags=["changelogs"])
app.include_router(updates.router, prefix="/api/v1/updates", tags=["updates"])
app.include_router(releases.router, prefix="/api/v1/releases", tags=["releases"])
app.include_router(payment.router, prefix="/api/v1/payment", tags=["payment"])
app.include_router(subscription.router, prefix="/api/v1/subscription", tags=["subscription"])
app.include_router(speech.router, prefix="/api/v1", tags=["speech"])
app.include_router(multimodal_models.router, prefix="/api/v1", tags=["multimodal-models"])
app.include_router(tips.router, prefix="/api/v1/tips", tags=["tips"])
app.include_router(tools.router, prefix="/api/v1/tools", tags=["tools"])
app.include_router(pinned_folders.router, prefix="/api/v1/pinned-folders", tags=["pinned-folders"])

# Admin routers
app.include_router(admin_users.router, prefix="/api/v1/admin/users", tags=["admin-users"])
app.include_router(admin_models.router, prefix="/api/v1/admin/models", tags=["admin-models"])
app.include_router(
    admin_providers.router, prefix="/api/v1/admin/providers", tags=["admin-providers"]
)
app.include_router(admin_prompts.router, prefix="/api/v1/admin/prompts", tags=["admin-prompts"])
app.include_router(admin_usage.router, prefix="/api/v1/admin/usage", tags=["admin-usage"])
app.include_router(
    admin_changelogs.router, prefix="/api/v1/admin/changelogs", tags=["admin-changelogs"]
)
app.include_router(
    admin_multimodal_models.router,
    prefix="/api/v1/admin/multimodal-models",
    tags=["admin-multimodal-models"],
)
app.include_router(
    admin_subscription.router,
    prefix="/api/v1/admin/users",
    tags=["admin-subscription"],
)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)
