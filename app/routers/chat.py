import json
from typing import AsyncGenerator

import httpx
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.config import settings
from app.core.logger import logger
from app.database import get_db
from app.dependencies import get_current_active_user
from app.models.enums import ReasoningType
from app.models.model import Model
from app.models.user import User
from app.schemas.chat import ChatRequest
from app.services.usage import check_quota, record_usage, reset_monthly_quota_if_needed

router = APIRouter()


# =============================================================================
# Helper Functions
# =============================================================================


def build_openai_messages(messages: list, system_prompt: str | None = None) -> list:
    """Build messages array for OpenAI API"""
    result = []

    if system_prompt:
        result.append({"role": "system", "content": system_prompt})

    for msg in messages:
        content = msg.content
        if isinstance(content, list):
            # Handle multimodal content
            content_parts = []
            for part in content:
                if hasattr(part, "model_dump"):
                    content_parts.append(part.model_dump())
                else:
                    content_parts.append(part)
            content = content_parts

        message = {"role": msg.role, "content": content}

        # Include tool_calls for assistant messages (tool invocation)
        if msg.tool_calls:
            message["tool_calls"] = [tc.model_dump() for tc in msg.tool_calls]

        # Include tool_call_id for tool result messages
        if msg.tool_call_id:
            message["tool_call_id"] = msg.tool_call_id

        result.append(message)

    return result


def get_model_id_for_api(
    model_id: str,
    thinking_enabled: bool,
    reasoning_type: ReasoningType,
) -> str:
    """Get the actual model ID to use for API call"""
    if not thinking_enabled:
        return model_id

    if reasoning_type == ReasoningType.THINKING_SUFFIX:
        if not model_id.endswith("-thinking"):
            return f"{model_id}-thinking"

    return model_id


def build_request_body(
    messages: list,
    model_id: str,
    thinking_enabled: bool,
    reasoning_type: ReasoningType,
    tools: list[dict] | None = None,
    tool_choice: str | dict | None = None,
) -> dict:
    """Build request body for OpenAI-compatible API"""
    body = {
        "model": model_id,
        "messages": messages,
        "stream": True,
        "stream_options": {"include_usage": True},  # Request usage info in stream
    }

    if thinking_enabled and reasoning_type == ReasoningType.THINKING_CONFIG:
        # DeepSeek style
        body["reasoning_content"] = True

    if thinking_enabled and reasoning_type == ReasoningType.REASONING_EFFORT:
        # GPT-5 style
        body["reasoning_effort"] = "high"

    # Forward client-defined tools to upstream API
    if tools:
        body["tools"] = tools
        if tool_choice:
            body["tool_choice"] = tool_choice

    return body


# =============================================================================
# Streaming Response
# =============================================================================


async def stream_response(
    request: ChatRequest, model: Model, user: User, db: Session
) -> AsyncGenerator[str, None]:
    """Stream response from OpenAI-compatible API (pure proxy, no server-side tool execution)"""
    logger.info(
        f"Chat stream started | user_id={user.id} | model={request.model} | "
        f"thinking={request.thinkingEnabled}"
    )

    # Build initial messages
    messages = build_openai_messages(request.messages, request.systemPrompt)

    # Get model ID for API
    api_model_id = get_model_id_for_api(
        request.model, request.thinkingEnabled, model.reasoningType
    )

    prompt_tokens = 0
    completion_tokens = 0

    # Build request body
    tools = [t.model_dump() for t in request.tools] if request.tools else None
    tool_choice = request.tool_choice

    body = build_request_body(
        messages,
        api_model_id,
        request.thinkingEnabled,
        model.reasoningType,
        tools,
        tool_choice,
    )

    stream_timeout = httpx.Timeout(connect=10.0, read=120.0, write=10.0, pool=10.0)
    async with httpx.AsyncClient(timeout=stream_timeout) as client:
        try:
            async with client.stream(
                "POST",
                f"{settings.OPENAI_BASE_URL}/v1/chat/completions",
                json=body,
                headers={
                    "Authorization": f"Bearer {settings.OPENAI_API_KEY}",
                    "Content-Type": "application/json",
                },
            ) as response:
                if response.status_code != 200:
                    error_body = await response.aread()
                    logger.error(
                        f"Chat API error | user_id={user.id} | model={api_model_id} | "
                        f"status={response.status_code}"
                    )
                    yield f"data: {json.dumps({'error': error_body.decode()})}\n\n"
                    return

                async for line in response.aiter_lines():
                    if not line or not line.startswith("data: "):
                        continue

                    data = line[6:]  # Remove "data: " prefix
                    if data == "[DONE]":
                        continue

                    try:
                        chunk = json.loads(data)

                        # Extract usage if present
                        if chunk.get("usage"):
                            prompt_tokens = chunk["usage"].get("prompt_tokens", 0)
                            completion_tokens = chunk["usage"].get("completion_tokens", 0)

                    except json.JSONDecodeError:
                        pass

                    # Forward the original chunk
                    yield f"data: {data}\n\n"

        except httpx.TimeoutException as e:
            logger.error(
                f"Chat stream timeout | user_id={user.id} | model={api_model_id} | error={e}"
            )
            yield f"data: {json.dumps({'error': 'Upstream service timeout. Please try again.'})}\n\n"
            return

        except httpx.RequestError as e:
            logger.error(
                f"Chat stream request error | user_id={user.id} | model={api_model_id} | "
                f"error={e}"
            )
            error_event = {"error": f"Upstream service error: {type(e).__name__}"}
            yield f"data: {json.dumps(error_event)}\n\n"
            return

    # Record usage
    if prompt_tokens > 0 or completion_tokens > 0:
        record_usage(
            db, user, model, prompt_tokens, completion_tokens, request.conversationId
        )
        logger.info(
            f"Chat stream completed | user_id={user.id} | model={request.model} | "
            f"prompt_tokens={prompt_tokens} | completion_tokens={completion_tokens}"
        )

    yield "data: [DONE]\n\n"


@router.post("/chat")
async def chat(
    request: ChatRequest,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """Chat endpoint with streaming response"""
    # Reset quota if needed
    reset_monthly_quota_if_needed(db, current_user)

    # Check quota（Electron 应用请求，包含订阅额度检查）
    if not check_quota(current_user, db=db):
        logger.warning(f"Chat blocked: insufficient quota | user_id={current_user.id}")
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED, detail="Insufficient quota"
        )

    # Get model
    model = db.query(Model).filter(Model.id == request.model, Model.isActive == True).first()

    if not model:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Model not found")

    return StreamingResponse(
        stream_response(request, model, current_user, db),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
