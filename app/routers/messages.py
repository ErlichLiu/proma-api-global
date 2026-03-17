"""
Anthropic Messages API compatible endpoint.

This module provides a /v1/messages endpoint that:
1. Authenticates via X-Api-Key header (for Agent SDK compatibility)
2. Records usage and bills the user
3. Forwards requests to upstream Anthropic-compatible API
4. Supports both streaming (SSE) and non-streaming responses
"""

import copy
import json
import time
from decimal import Decimal
from typing import AsyncGenerator, Optional, Tuple

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import Response, StreamingResponse
from sqlalchemy.orm import Session

from app.config import settings
from app.core.http_client import get_anthropic_client
from app.core.logger import logger
from app.database import get_db
from app.dependencies import get_user_and_api_key
from app.models.api_key import ApiKey
from app.models.model import Model
from app.models.user import User
from app.services.api_key import check_user_quota, record_api_key_usage

router = APIRouter()

# Default pricing per 1M tokens (USD) - fallback if model not in database
DEFAULT_INPUT_PRICE = Decimal("3.00")
DEFAULT_OUTPUT_PRICE = Decimal("15.00")
DEFAULT_CACHE_CREATION_PRICE = Decimal("3.75")
DEFAULT_CACHE_READ_PRICE = Decimal("0.30")

# Model pricing cache: model_id -> (cached_at, pricing_tuple)
_pricing_cache: dict[str, tuple[float, Tuple[Decimal, Decimal, Decimal, Decimal]]] = {}
_PRICING_CACHE_TTL = 1800  # 30 minutes


def get_model_pricing(db: Session, model_id: str) -> Tuple[Decimal, Decimal, Decimal, Decimal]:
    """
    Get pricing for a model from database with 30-minute in-memory cache.

    Returns: (input_price, output_price, cache_creation_price, cache_read_price)
    Fallback to defaults if model not found or cache pricing not configured.
    """
    now = time.time()

    # 缓存命中且未过期，直接返回
    cached = _pricing_cache.get(model_id)
    if cached and now - cached[0] < _PRICING_CACHE_TTL:
        return cached[1]

    # 缓存未命中或已过期，查数据库
    model = db.query(Model).filter(Model.id == model_id).first()

    if not model:
        logger.warning(f"[Messages] Model not found in database: {model_id}, using default pricing")
        result = (
            DEFAULT_INPUT_PRICE,
            DEFAULT_OUTPUT_PRICE,
            DEFAULT_CACHE_CREATION_PRICE,
            DEFAULT_CACHE_READ_PRICE,
        )
        _pricing_cache[model_id] = (now, result)
        return result

    input_price = model.inputPricePer1M or DEFAULT_INPUT_PRICE
    output_price = model.outputPricePer1M or DEFAULT_OUTPUT_PRICE
    cache_creation_price = model.cacheCreationPricePer1M or DEFAULT_CACHE_CREATION_PRICE
    cache_read_price = model.cacheReadPricePer1M or DEFAULT_CACHE_READ_PRICE

    result = (input_price, output_price, cache_creation_price, cache_read_price)
    _pricing_cache[model_id] = (now, result)

    logger.debug(
        f"[Messages] Model pricing loaded | model={model_id} | "
        f"input=${input_price} | output=${output_price} | "
        f"cache_create=${cache_creation_price} | cache_read=${cache_read_price}"
    )

    return result


def calculate_anthropic_cost(
    input_tokens: int,
    output_tokens: int,
    cache_creation_tokens: int = 0,
    cache_read_tokens: int = 0,
    input_price: Decimal = DEFAULT_INPUT_PRICE,
    output_price: Decimal = DEFAULT_OUTPUT_PRICE,
    cache_creation_price: Decimal = DEFAULT_CACHE_CREATION_PRICE,
    cache_read_price: Decimal = DEFAULT_CACHE_READ_PRICE,
) -> Decimal:
    """Calculate cost based on Anthropic token usage."""
    input_cost = (Decimal(input_tokens) * input_price) / Decimal(1_000_000)
    output_cost = (Decimal(output_tokens) * output_price) / Decimal(1_000_000)
    cache_creation_cost = (Decimal(cache_creation_tokens) * cache_creation_price) / Decimal(
        1_000_000
    )
    cache_read_cost = (Decimal(cache_read_tokens) * cache_read_price) / Decimal(1_000_000)
    return input_cost + output_cost + cache_creation_cost + cache_read_cost


def extract_usage_from_response(response_data: dict) -> dict:
    """Extract token usage from Anthropic API response."""
    usage = response_data.get("usage", {})
    return {
        "input_tokens": usage.get("input_tokens", 0),
        "output_tokens": usage.get("output_tokens", 0),
        "cache_creation_input_tokens": usage.get("cache_creation_input_tokens", 0),
        "cache_read_input_tokens": usage.get("cache_read_input_tokens", 0),
    }


def get_client_info(request: Request) -> Tuple[Optional[str], Optional[str]]:
    """Extract client IP and user agent from request."""
    # Get real IP (handle proxy headers)
    forwarded_for = request.headers.get("X-Forwarded-For")
    if forwarded_for:
        ip_address = forwarded_for.split(",")[0].strip()
    else:
        ip_address = request.client.host if request.client else None

    user_agent = request.headers.get("User-Agent")

    return ip_address, user_agent


def prepare_upstream_headers(
    request: Request,
    ip_address: Optional[str] = None,
) -> dict:
    """
    Prepare headers for forwarding to upstream Anthropic API.

    Preserves important Anthropic-specific headers from the client request:
    - anthropic-beta: For beta features like Prompt Caching
    - anthropic-request-id: For request tracking and idempotency
    - anthropic-version: For API version compatibility

    Args:
        request: FastAPI Request object containing original client headers
        ip_address: Optional client IP address for X-Forwarded-For

    Returns:
        Dictionary of headers to send to upstream API
    """
    headers = {
        "x-api-key": settings.ANTHROPIC_API_KEY,
        "Content-Type": "application/json",
    }

    # Preserve User-Agent if provided by client, otherwise use default
    user_agent = request.headers.get("User-Agent")
    if user_agent:
        headers["User-Agent"] = user_agent
    else:
        # Default User-Agent identifying the proxy as Agent SDK compatible
        headers["User-Agent"] = "claude-cli/2.1.11 (external, claude-vscode, agent-sdk/0.2.11)"

    # Preserve anthropic-version if provided by client, otherwise use default
    anthropic_version = request.headers.get("anthropic-version")
    if anthropic_version:
        headers["anthropic-version"] = anthropic_version
    else:
        headers["anthropic-version"] = "2023-06-01"

    # Preserve anthropic-beta for beta features (e.g., prompt-caching-2024-07-31)
    # Filter out unsupported beta features that we don't want to forward upstream
    # Use prefix matching to block all versions of context-management beta
    # Handle both comma-separated values and multiple headers with same name
    all_betas: list[str] = []
    for value in request.headers.getlist("anthropic-beta"):
        all_betas.extend(b.strip() for b in value.split(",") if b.strip())
    if all_betas:
        blocked_beta_prefixes = ("context-management-",)
        filtered = [b for b in all_betas if not b.startswith(blocked_beta_prefixes)]
        if filtered:
            headers["anthropic-beta"] = ",".join(filtered)

    # Preserve anthropic-request-id for request tracking and idempotency
    request_id = request.headers.get("anthropic-request-id")
    if request_id:
        headers["anthropic-request-id"] = request_id

    # Forward client IP for rate limiting and abuse detection
    if ip_address:
        headers["X-Forwarded-For"] = ip_address
        headers["X-Real-IP"] = ip_address

    return headers


def _is_thinking_signature_error(status_code: int, error_body: str) -> bool:
    """
    Detect if a 400 error is caused by invalid thinking block signature.

    When upstream channels switch, thinking block signatures from the previous
    channel become invalid, causing errors like:
    "Invalid `signature` in 'thinking' block"
    """
    if status_code != 400:
        return False

    error_lower = error_body.lower()
    return "invalid" in error_lower and "signature" in error_lower and "thinking" in error_lower


def _strip_thinking_blocks(request_body: dict) -> dict:
    """
    Remove thinking blocks from assistant messages for retry.

    Thinking blocks carry signatures tied to a specific upstream instance.
    Stripping them allows the request to succeed on a different channel.

    Returns:
        Deep copy of request_body with thinking blocks removed from assistant messages.
    """
    body = copy.deepcopy(request_body)

    for message in body.get("messages", []):
        if message.get("role") != "assistant":
            continue
        content = message.get("content")
        if not isinstance(content, list):
            continue
        message["content"] = [
            block
            for block in content
            if not (isinstance(block, dict) and block.get("type") == "thinking")
        ]

    return body


async def forward_streaming_response(
    request: Request,
    request_body: dict,
    user: User,
    api_key: Optional[ApiKey],
    db: Session,
    ip_address: Optional[str],
    user_agent: Optional[str],
) -> AsyncGenerator[bytes, None]:
    """
    Forward streaming request to upstream and yield SSE events.
    Accumulates usage data and records it after stream completes.

    According to Anthropic API documentation:
    - message_start: Contains initial usage (input_tokens, cache tokens)
    - message_delta: Contains final usage including output_tokens
    - We use the last received usage data as the authoritative source
    """
    start_time = time.time()
    model_id = request_body.get("model", "unknown")

    # Get model pricing from database
    input_price, output_price, cache_creation_price, cache_read_price = get_model_pricing(
        db, model_id
    )

    # Accumulated usage across all events
    total_input_tokens = 0
    total_output_tokens = 0
    total_cache_creation_tokens = 0
    total_cache_read_tokens = 0
    response_status = 200
    error_message = None
    received_message_stop = False  # Track if stream completed successfully

    client = get_anthropic_client()
    try:
        # Prepare headers for upstream API
        headers = prepare_upstream_headers(request, ip_address)
        need_retry = False

        # --- First attempt ---
        async with client.stream(
            "POST",
            f"{settings.ANTHROPIC_BASE_URL}/v1/messages",
            json=request_body,
            headers=headers,
        ) as response:
            response_status = response.status_code

            if response.status_code != 200:
                error_body = await response.aread()
                error_message = error_body.decode()

                # Check if this is a thinking signature error that we can retry
                if _is_thinking_signature_error(response.status_code, error_message):
                    need_retry = True
                    logger.warning(
                        f"[Messages] Invalid thinking signature, retrying without "
                        f"thinking blocks | user_id={user.id} | "
                        f"original_error={error_message[:200]}"
                    )
                else:
                    logger.error(
                        f"[Messages] Upstream error | user_id={user.id} | "
                        f"status={response.status_code} | error={error_message[:200]}"
                    )
                    yield f"event: error\ndata: {error_message}\n\n".encode()
                    return
            else:
                # Success — stream the response and parse usage
                async for line in response.aiter_lines():
                    yield f"{line}\n".encode()

                    if not line:
                        continue

                    if line.startswith("data: "):
                        try:
                            data = json.loads(line[6:])
                            event_type = data.get("type")

                            if event_type == "message_start":
                                message = data.get("message", {})
                                usage = message.get("usage", {})
                                total_input_tokens = usage.get("input_tokens", 0)
                                total_cache_creation_tokens = usage.get(
                                    "cache_creation_input_tokens", 0
                                )
                                total_cache_read_tokens = usage.get("cache_read_input_tokens", 0)
                                logger.debug(
                                    f"[Messages] message_start usage | "
                                    f"input={total_input_tokens} | "
                                    f"cache_create={total_cache_creation_tokens} | "
                                    f"cache_read={total_cache_read_tokens}"
                                )

                            elif event_type == "message_delta":
                                usage = data.get("usage", {})
                                if usage:
                                    total_output_tokens = usage.get(
                                        "output_tokens", total_output_tokens
                                    )
                                    if "input_tokens" in usage:
                                        total_input_tokens = usage.get(
                                            "input_tokens", total_input_tokens
                                        )
                                    if "cache_creation_input_tokens" in usage:
                                        total_cache_creation_tokens = usage.get(
                                            "cache_creation_input_tokens",
                                            total_cache_creation_tokens,
                                        )
                                    if "cache_read_input_tokens" in usage:
                                        total_cache_read_tokens = usage.get(
                                            "cache_read_input_tokens",
                                            total_cache_read_tokens,
                                        )
                                    logger.debug(
                                        f"[Messages] message_delta usage | "
                                        f"input={total_input_tokens} | "
                                        f"output={total_output_tokens} | "
                                        f"cache_create={total_cache_creation_tokens} | "
                                        f"cache_read={total_cache_read_tokens}"
                                    )

                            elif event_type == "message_stop":
                                received_message_stop = True
                                logger.debug("[Messages] Received message_stop event")

                        except json.JSONDecodeError:
                            pass

                # First attempt succeeded, skip retry
                need_retry = False

        # --- Retry with sanitized body (only if channel switch error) ---
        if need_retry:
            retry_body = _strip_thinking_blocks(request_body)

            async with client.stream(
                "POST",
                f"{settings.ANTHROPIC_BASE_URL}/v1/messages",
                json=retry_body,
                headers=headers,
            ) as response:
                response_status = response.status_code

                if response.status_code != 200:
                    error_body = await response.aread()
                    error_message = error_body.decode()
                    logger.error(
                        f"[Messages] Retry also failed | user_id={user.id} | "
                        f"status={response.status_code} | error={error_message[:200]}"
                    )
                    yield f"event: error\ndata: {error_message}\n\n".encode()
                    return

                async for line in response.aiter_lines():
                    yield f"{line}\n".encode()

                    if not line:
                        continue

                    if line.startswith("data: "):
                        try:
                            data = json.loads(line[6:])
                            event_type = data.get("type")

                            if event_type == "message_start":
                                message = data.get("message", {})
                                usage = message.get("usage", {})
                                total_input_tokens = usage.get("input_tokens", 0)
                                total_cache_creation_tokens = usage.get(
                                    "cache_creation_input_tokens", 0
                                )
                                total_cache_read_tokens = usage.get("cache_read_input_tokens", 0)

                            elif event_type == "message_delta":
                                usage = data.get("usage", {})
                                if usage:
                                    total_output_tokens = usage.get(
                                        "output_tokens", total_output_tokens
                                    )
                                    if "input_tokens" in usage:
                                        total_input_tokens = usage.get(
                                            "input_tokens", total_input_tokens
                                        )
                                    if "cache_creation_input_tokens" in usage:
                                        total_cache_creation_tokens = usage.get(
                                            "cache_creation_input_tokens",
                                            total_cache_creation_tokens,
                                        )
                                    if "cache_read_input_tokens" in usage:
                                        total_cache_read_tokens = usage.get(
                                            "cache_read_input_tokens",
                                            total_cache_read_tokens,
                                        )

                            elif event_type == "message_stop":
                                received_message_stop = True

                        except json.JSONDecodeError:
                            pass

    except httpx.TimeoutException as e:
        error_message = f"Request timeout: {str(e)}"
        response_status = 504
        logger.error(f"[Messages] Timeout | user_id={user.id} | error={error_message}")
        yield f"event: error\ndata: {json.dumps({'error': error_message})}\n\n".encode()

    except httpx.RequestError as e:
        error_message = f"Request error: {str(e)}"
        response_status = 502
        logger.error(f"[Messages] Request error | user_id={user.id} | error={error_message}")
        yield f"event: error\ndata: {json.dumps({'error': error_message})}\n\n".encode()

    # Calculate duration
    duration_ms = int((time.time() - start_time) * 1000)

    # Validate usage data
    if not received_message_stop and response_status == 200:
        logger.warning(
            f"[Messages] Stream completed without message_stop event | user_id={user.id} | "
            f"model={model_id} | This may indicate an incomplete stream"
        )

    if response_status == 200 and (total_input_tokens == 0 and total_output_tokens == 0):
        logger.warning(
            f"[Messages] Stream completed with zero tokens | user_id={user.id} | "
            f"model={model_id} | This may indicate a usage tracking error"
        )

    # Calculate cost using database pricing
    total_cost = calculate_anthropic_cost(
        total_input_tokens,
        total_output_tokens,
        total_cache_creation_tokens,
        total_cache_read_tokens,
        input_price,
        output_price,
        cache_creation_price,
        cache_read_price,
    )

    # Record usage if we have an API key
    if api_key:
        record_api_key_usage(
            db=db,
            api_key=api_key,
            user=user,
            endpoint="/v1/messages",
            model_id=model_id,
            input_tokens=total_input_tokens,
            output_tokens=total_output_tokens,
            cache_creation_input_tokens=total_cache_creation_tokens,
            cache_read_input_tokens=total_cache_read_tokens,
            total_cost=total_cost,
            response_status=response_status,
            error_message=error_message,
            duration_ms=duration_ms,
            ip_address=ip_address,
            user_agent=user_agent,
        )

    logger.info(
        f"[Messages] Stream completed | user_id={user.id} | model={model_id} | "
        f"input={total_input_tokens} | output={total_output_tokens} | "
        f"cache_create={total_cache_creation_tokens} | cache_read={total_cache_read_tokens} | "
        f"cost=${total_cost:.6f} | duration={duration_ms}ms | "
        f"pricing: in=${input_price}/out=${output_price}"
    )


async def forward_non_streaming_request(
    request: Request,
    request_body: dict,
    user: User,
    api_key: Optional[ApiKey],
    db: Session,
    ip_address: Optional[str],
    user_agent: Optional[str],
) -> Response:
    """
    Forward non-streaming request to upstream and return response.
    Records usage after receiving response.
    """
    start_time = time.time()
    model_id = request_body.get("model", "unknown")

    # Get model pricing from database
    input_price, output_price, cache_creation_price, cache_read_price = get_model_pricing(
        db, model_id
    )

    client = get_anthropic_client()
    try:
        # Prepare headers for upstream API
        headers = prepare_upstream_headers(request, ip_address)

        response = await client.post(
            f"{settings.ANTHROPIC_BASE_URL}/v1/messages",
            json=request_body,
            headers=headers,
        )

        duration_ms = int((time.time() - start_time) * 1000)
        response_status = response.status_code
        error_message = None

        if response.status_code != 200:
            error_message = response.text[:500]

            # Retry once if thinking signature is invalid (upstream channel switch)
            if _is_thinking_signature_error(response.status_code, error_message):
                logger.warning(
                    f"[Messages] Invalid thinking signature, retrying | "
                    f"user_id={user.id} | original_error={error_message[:200]}"
                )
                retry_body = _strip_thinking_blocks(request_body)
                response = await client.post(
                    f"{settings.ANTHROPIC_BASE_URL}/v1/messages",
                    json=retry_body,
                    headers=headers,
                )
                duration_ms = int((time.time() - start_time) * 1000)
                response_status = response.status_code

                if response.status_code != 200:
                    error_message = response.text[:500]
                    logger.error(
                        f"[Messages] Retry also failed | user_id={user.id} | "
                        f"status={response.status_code} | error={error_message}"
                    )

                    if api_key:
                        record_api_key_usage(
                            db=db,
                            api_key=api_key,
                            user=user,
                            endpoint="/v1/messages",
                            model_id=model_id,
                            response_status=response_status,
                            error_message=error_message,
                            duration_ms=duration_ms,
                            ip_address=ip_address,
                            user_agent=user_agent,
                        )

                    return Response(
                        content=response.content,
                        status_code=response.status_code,
                        headers={"Content-Type": "application/json"},
                    )
                # else: retry succeeded, fall through to success path below
            else:
                logger.error(
                    f"[Messages] Upstream error | user_id={user.id} | "
                    f"status={response.status_code} | error={error_message}"
                )

                if api_key:
                    record_api_key_usage(
                        db=db,
                        api_key=api_key,
                        user=user,
                        endpoint="/v1/messages",
                        model_id=model_id,
                        response_status=response_status,
                        error_message=error_message,
                        duration_ms=duration_ms,
                        ip_address=ip_address,
                        user_agent=user_agent,
                    )

                return Response(
                    content=response.content,
                    status_code=response.status_code,
                    headers={"Content-Type": "application/json"},
                )

        # Parse response to extract usage
        response_data = response.json()
        usage = extract_usage_from_response(response_data)

        # Validate usage data
        if usage["input_tokens"] == 0 and usage["output_tokens"] == 0:
            logger.warning(
                f"[Messages] Response has zero tokens | user_id={user.id} | model={model_id}"
            )

        # Calculate cost using database pricing
        total_cost = calculate_anthropic_cost(
            usage["input_tokens"],
            usage["output_tokens"],
            usage["cache_creation_input_tokens"],
            usage["cache_read_input_tokens"],
            input_price,
            output_price,
            cache_creation_price,
            cache_read_price,
        )

        # Record usage
        if api_key:
            record_api_key_usage(
                db=db,
                api_key=api_key,
                user=user,
                endpoint="/v1/messages",
                model_id=model_id,
                input_tokens=usage["input_tokens"],
                output_tokens=usage["output_tokens"],
                cache_creation_input_tokens=usage["cache_creation_input_tokens"],
                cache_read_input_tokens=usage["cache_read_input_tokens"],
                total_cost=total_cost,
                response_status=response_status,
                duration_ms=duration_ms,
                ip_address=ip_address,
                user_agent=user_agent,
            )

        logger.info(
            f"[Messages] Request completed | user_id={user.id} | model={model_id} | "
            f"input={usage['input_tokens']} | output={usage['output_tokens']} | "
            f"cache_create={usage['cache_creation_input_tokens']} | "
            f"cache_read={usage['cache_read_input_tokens']} | "
            f"cost=${total_cost:.6f} | duration={duration_ms}ms | "
            f"pricing: in=${input_price}/out=${output_price}"
        )

        return Response(
            content=response.content,
            status_code=response.status_code,
            headers={"Content-Type": "application/json"},
        )

    except httpx.TimeoutException as e:
        duration_ms = int((time.time() - start_time) * 1000)
        error_message = f"Request timeout: {str(e)}"
        logger.error(f"[Messages] Timeout | user_id={user.id} | error={error_message}")

        if api_key:
            record_api_key_usage(
                db=db,
                api_key=api_key,
                user=user,
                endpoint="/v1/messages",
                model_id=model_id,
                response_status=504,
                error_message=error_message,
                duration_ms=duration_ms,
                ip_address=ip_address,
                user_agent=user_agent,
            )

        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="Request to upstream API timed out",
        )

    except httpx.RequestError as e:
        duration_ms = int((time.time() - start_time) * 1000)
        error_message = f"Request error: {str(e)}"
        logger.error(f"[Messages] Request error | user_id={user.id} | error={error_message}")

        if api_key:
            record_api_key_usage(
                db=db,
                api_key=api_key,
                user=user,
                endpoint="/v1/messages",
                model_id=model_id,
                response_status=502,
                error_message=error_message,
                duration_ms=duration_ms,
                ip_address=ip_address,
                user_agent=user_agent,
            )

        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Failed to connect to upstream API",
        )


@router.post("")
async def create_message(
    request: Request,
    auth_result: Tuple[User, Optional[ApiKey]] = Depends(get_user_and_api_key),
    db: Session = Depends(get_db),
):
    """
    Create a message using the Anthropic Messages API format.

    This endpoint is compatible with the Anthropic SDK and Claude Agent SDK.
    It authenticates via X-Api-Key header or Authorization Bearer token,
    forwards the request to the upstream Anthropic API, and records usage
    for billing purposes.

    Supports both streaming (SSE) and non-streaming responses based on the
    `stream` parameter in the request body.
    """
    user, api_key = auth_result

    # Parse request body (需要先拿到 model 才能判断是否可以走订阅额度)
    try:
        request_body = await request.json()
    except json.JSONDecodeError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "type": "error",
                "error": {
                    "type": "invalid_request_error",
                    "message": "Invalid JSON in request body",
                },
            },
        )

    model_id = request_body.get("model", "unknown")

    # Check user quota（SYSTEM key 或 claude 模型也检查订阅额度）
    if not check_user_quota(user, api_key=api_key, db=db, model_id=model_id):
        logger.warning(f"[Messages] Quota exceeded | user_id={user.id}")
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail={
                "type": "error",
                "error": {
                    "type": "insufficient_quota",
                    "message": "Your account has insufficient credits. Please recharge to continue.",
                },
            },
        )

    # Strip unsupported body parameters
    had_context_management = "context_management" in request_body
    request_body.pop("context_management", None)
    if had_context_management:
        logger.info(
            "[Messages] Stripped context_management from request body | "
            f"anthropic-beta={request.headers.get('anthropic-beta')}"
        )

    # Get client info
    ip_address, user_agent = get_client_info(request)

    # Check if streaming is requested
    is_streaming = request_body.get("stream", False)

    logger.info(
        f"[Messages] Request received | user_id={user.id} | "
        f"model={request_body.get('model')} | stream={is_streaming} | "
        f"api_key_id={api_key.id if api_key else 'jwt'}"
    )

    if is_streaming:
        return StreamingResponse(
            forward_streaming_response(
                request, request_body, user, api_key, db, ip_address, user_agent
            ),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )
    else:
        return await forward_non_streaming_request(
            request, request_body, user, api_key, db, ip_address, user_agent
        )


@router.post("/count_tokens")
async def count_tokens(
    request: Request,
    auth_result: Tuple[User, Optional[ApiKey]] = Depends(get_user_and_api_key),
    db: Session = Depends(get_db),
):
    """
    Count tokens for a message without sending it.
    Forwards to upstream Anthropic API's count_tokens endpoint.
    """
    user, api_key = auth_result

    try:
        request_body = await request.json()
    except json.JSONDecodeError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "type": "error",
                "error": {
                    "type": "invalid_request_error",
                    "message": "Invalid JSON in request body",
                },
            },
        )

    # Get client info for IP forwarding
    ip_address, _ = get_client_info(request)

    # Strip unsupported body parameters
    request_body.pop("context_management", None)

    client = get_anthropic_client()
    try:
        # Prepare headers for upstream API
        headers = prepare_upstream_headers(request, ip_address)

        response = await client.post(
            f"{settings.ANTHROPIC_BASE_URL}/v1/messages/count_tokens",
            json=request_body,
            headers=headers,
            timeout=30.0,
        )

        return Response(
            content=response.content,
            status_code=response.status_code,
            headers={"Content-Type": "application/json"},
        )

    except httpx.RequestError as e:
        logger.error(f"[Messages] Count tokens error | user_id={user.id} | error={e}")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Failed to connect to upstream API",
        )
