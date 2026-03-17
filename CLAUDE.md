# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

Proma API is a FastAPI backend for an AI chat application. It provides user authentication, AI model management, conversation handling, streaming chat capabilities, and payment processing (Stripe, WeChat Pay).

## Development Commands

```bash
# Install dependencies
uv sync

# Run development server
uv run uvicorn app.main:app --reload --port 8000

# Run with custom host (for remote access)
uv run uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

# Lint and format
uv run ruff check .
uv run ruff format .

# Run tests
uv run pytest
uv run pytest tests/test_auth.py -v
uv run pytest -k "test_function_name"  # Run specific test

# Auto-fix linting issues
uv run ruff check --fix .

# Database migrations (manual SQL)
# Create new migration: migrations/YYYY_MM_DD_description.sql
# Apply manually via MySQL client or admin tool

# Deploy (pulls latest, restarts systemd service)
./deploy-api.sh
```

## Architecture

### Core Structure

- **app/main.py** - FastAPI application entry point, middleware setup, router registration
- **app/config.py** - Pydantic settings loaded from `.env`, provides `settings` singleton
- **app/database.py** - SQLAlchemy sync/async engines and session factories
- **app/dependencies.py** - FastAPI dependency injection (auth, user retrieval)

### Layers

```
routers/     → API endpoints (thin layer, validation + routing)
services/    → Business logic (auth, email, oss, usage, payment, vip, speech)
models/      → SQLAlchemy ORM models
schemas/     → Pydantic request/response schemas
configs/     → Business configuration (payment tiers, discount levels)
utils/       → Pure utilities (password hashing, CUID generation)
core/        → Cross-cutting concerns (logger)
middleware/  → HTTP middleware (logging)
```

### Authentication Flow

1. **JWT tokens** via `python-jose`, secret from `AUTH_SECRET`
2. **API Key authentication** (for SDK compatibility):
   - `X-Api-Key: pk_xxxxx` header (Anthropic SDK style)
   - `Authorization: Bearer pk_xxxxx` (OpenAI SDK style)
   - `Authorization: Bearer eyJhbG...` (JWT fallback)
3. Dependency chain: `get_current_user` → `get_current_active_user` → `get_admin_user` / `get_super_admin_user`
4. SDK-compatible dependencies: `get_user_from_api_key` → returns `(User, ApiKey | None)` tuple
5. Three roles: `USER`, `ADMIN`, `SUPER_ADMIN`
6. User statuses: `PENDING` (needs email verification), `APPROVED`, `DISABLED`

### Chat Streaming & SDK Compatibility

**Chat Endpoint** (`/api/v1/chat`) uses SSE streaming:
- Proxies to OpenAI-compatible API (`OPENAI_BASE_URL`)
- Tracks token usage per request
- Supports reasoning modes: `THINKING_SUFFIX` (Claude/Gemini), `THINKING_CONFIG` (DeepSeek), `REASONING_EFFORT` (GPT-5)
- Tool calling via `get_available_tools()` (currently: Tavily web search)

**SDK-Compatible Endpoints**:
- `/v1/messages` - Anthropic SDK format (Claude API)
- `/v1/chat/completions` - OpenAI SDK format
- `/v1/models` - OpenAI models list
- Both support JWT and API Key authentication (see Authentication Flow)

### Payment System

- **Stripe**: International payments (USD) via checkout sessions
- **WeChat Pay**: Chinese payments (CNY) via Native Pay QR codes
- Recharge tiers defined in `app/configs/payment.py`: basic ($10), standard ($20), premium ($40)
- VIP discount system (10% off) verified via OneAPI usage history (`ONE_API_URL`)
- Payment orders tracked in `PaymentOrder` model with status lifecycle: `PENDING` → `PAID` → `COMPLETED`

### Database

- MySQL with both sync (`pymysql`) and async (`aiomysql`) drivers
- Separate engines: `engine` (sync), `async_engine` (async SSE streaming)
- Models use `cuid2` for ID generation
- Billing modes: `PREPAID` (credits) or `SUBSCRIPTION` (monthly quota)
- Usage tracking: quota reset and balance checks in `app/services/usage.py`
- Migrations stored in `migrations/` directory (manual SQL files, named by date)

**Key Models**:
- `User` - authentication, billing mode, balance/quota
- `ApiKey` - SDK authentication with `pk_` prefix
- `Model` / `MultimodalModel` - AI model configurations
- `Conversation` / `Message` - chat history
- `PaymentOrder` - Stripe/WeChat payment tracking
- `Usage` / `ToolUsageLog` - token/cost tracking

## Code Conventions

- Never use `any` type - create interfaces (TypeScript convention applied to Python type hints)
- Use `pnpm` for Node.js packages (if any)
- Use Loguru for logging: `from app.core.logger import logger`
- Ruff for linting (line length 100, Python 3.11+)

**Patterns to Follow**:
- **Async/Sync separation**: Use `get_db()` for sync, `get_async_db()` for streaming responses
- **Authentication choice**: Use `get_current_active_user` for web endpoints, `get_user_from_api_key` for SDK compatibility
- **Usage tracking**: Always call `check_quota()` before operations, `record_usage()` after
- **Global HTTP clients**: Use shared `httpx.AsyncClient` instances (see `app/services/groq_asr.py`), close in lifespan handler
- **CUID generation**: Use `cuid2.cuid()` for model IDs, never UUIDs
- **Error responses**: Raise `HTTPException` with appropriate status codes, detail messages appear in API responses

## Environment Variables

Key configuration (see `.env.example`):

**Core**:
- `DATABASE_URL` - MySQL connection string (or use individual DATABASE_* vars)
- `AUTH_SECRET` - JWT signing key (required)
- `DEBUG` - Set to `True` to enable `/api/docs` and `/api/redoc`

**AI Services**:
- `OPENAI_BASE_URL`, `OPENAI_API_KEY` - AI API proxy (OpenAI-compatible)
- `ANTHROPIC_BASE_URL`, `ANTHROPIC_API_KEY` - Anthropic API for Agent SDK
- `TAVILY_API_KEY` - Web search tool (optional)

**Payment**:
- `STRIPE_*` - Stripe payment keys, price IDs, and webhook secret
- `WECHAT_*` - WeChat Pay credentials (APPID, MCHID, APIV3_KEY, cert keys)
- `ONE_API_URL`, `ONEAPI_ACCESS_TOKEN` - VIP verification via usage history

**External Services**:
- `RESEND_API_KEY` - Email service for verification
- `OSS_*` - Alibaba Cloud OSS for file storage (region, keys, buckets)
- `DOUBAO_*`, `GROQ_API_KEY` - Speech recognition (ASR) services
- `WEB_BASE_URL`, `API_BASE_URL` - Frontend and API URLs for callbacks

**Logging**:
- `LOG_LEVEL`, `LOG_FORMAT`, `LOG_DIR` - Loguru configuration
- `LOG_RETENTION_DAYS` - Log file retention period

**Database Pool** (adjust for production):
- `DATABASE_POOL_SIZE`, `DATABASE_MAX_OVERFLOW`, `DATABASE_POOL_TIMEOUT`, `DATABASE_POOL_RECYCLE`

## API Documentation

- Swagger UI: http://localhost:8000/api/docs
- ReDoc: http://localhost:8000/api/redoc
