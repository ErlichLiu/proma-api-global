"""
OpenAI Chat Completions API compatible endpoint.

This module provides a /v1/chat/completions endpoint that:
1. Authenticates via X-Api-Key header or Authorization Bearer token
2. Records usage and bills the user based on model configuration
3. Forwards requests to upstream OpenAI-compatible API
4. Supports both streaming (SSE) and non-streaming responses
"""

import json
import time
from decimal import Decimal
from typing import AsyncGenerator, Optional, Tuple

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import Response, StreamingResponse
from sqlalchemy.orm import Session

from app.config import settings
from app.core.http_client import get_openai_client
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


def get_model_pricing(db: Session, model_id: str) -> Tuple[Decimal, Decimal]:
    """Get pricing for a model from database, fallback to defaults."""
    model = db.query(Model).filter(Model.id == model_id).first()
    if model:
        return model.inputPricePer1M, model.outputPricePer1M
    return DEFAULT_INPUT_PRICE, DEFAULT_OUTPUT_PRICE


def calculate_openai_cost(
    input_tokens: int,
    output_tokens: int,
    input_price: Decimal = DEFAULT_INPUT_PRICE,
    output_price: Decimal = DEFAULT_OUTPUT_PRICE,
) -> Decimal:
    """Calculate cost based on OpenAI token usage."""
    input_cost = (Decimal(input_tokens) * input_price) / Decimal(1_000_000)
    output_cost = (Decimal(output_tokens) * output_price) / Decimal(1_000_000)
    return input_cost + output_cost


def extract_usage_from_openai_response(response_data: dict) -> dict:
    """Extract token usage from OpenAI API response."""
    usage = response_data.get("usage", {})
    return {
        "prompt_tokens": usage.get("prompt_tokens", 0),
        "completion_tokens": usage.get("completion_tokens", 0),
        "total_tokens": usage.get("total_tokens", 0),
    }


def get_client_info(request: Request) -> Tuple[Optional[str], Optional[str]]:
    """Extract client IP and user agent from request."""
    forwarded_for = request.headers.get("X-Forwarded-For")
    if forwarded_for:
        ip_address = forwarded_for.split(",")[0].strip()
    else:
        ip_address = request.client.host if request.client else None

    user_agent = request.headers.get("User-Agent")
    return ip_address, user_agent


async def forward_streaming_response(
    request_body: dict,
    user: User,
    api_key: Optional[ApiKey],
    db: Session,
    ip_address: Optional[str],
    user_agent: Optional[str],
    input_price: Decimal,
    output_price: Decimal,
) -> AsyncGenerator[bytes, None]:
    """
    Forward streaming request to upstream and yield SSE events.
    Accumulates usage data and records it after stream completes.
    """
    start_time = time.time()
    model_id = request_body.get("model", "unknown")

    # Accumulated usage
    total_prompt_tokens = 0
    total_completion_tokens = 0
    response_status = 200
    error_message = None

    client = get_openai_client()
    try:
        # Prepare headers with client IP forwarding
        headers = {
            "Authorization": f"Bearer {settings.OPENAI_API_KEY}",
            "Content-Type": "application/json",
        }
        if ip_address:
            headers["X-Forwarded-For"] = ip_address
            headers["X-Real-IP"] = ip_address

        async with client.stream(
            "POST",
            f"{settings.OPENAI_BASE_URL}/v1/chat/completions",
            json=request_body,
            headers=headers,
        ) as response:
            response_status = response.status_code

            if response.status_code != 200:
                error_body = await response.aread()
                error_message = error_body.decode()
                logger.error(
                    f"[Completions] Upstream error | user_id={user.id} | "
                    f"status={response.status_code} | error={error_message[:200]}"
                )
                yield f"data: {error_message}\n\n".encode()
                return

            async for line in response.aiter_lines():
                # Forward the line as-is (including empty lines for SSE event separation)
                yield f"{line}\n".encode()

                if not line:
                    continue

                # Parse event to extract usage
                if line.startswith("data: "):
                    data_str = line[6:]
                    if data_str == "[DONE]":
                        continue
                    try:
                        data = json.loads(data_str)
                        # Extract usage if present (usually in the last chunk)
                        usage = data.get("usage")
                        if usage:
                            total_prompt_tokens = usage.get("prompt_tokens", 0)
                            total_completion_tokens = usage.get("completion_tokens", 0)
                    except json.JSONDecodeError:
                        pass

    except httpx.TimeoutException as e:
        error_message = f"Request timeout: {str(e)}"
        response_status = 504
        logger.error(f"[Completions] Timeout | user_id={user.id} | error={error_message}")
        yield f"data: {json.dumps({'error': {'message': error_message}})}\n\n".encode()

    except httpx.RequestError as e:
        error_message = f"Request error: {str(e)}"
        response_status = 502
        logger.error(f"[Completions] Request error | user_id={user.id} | error={error_message}")
        yield f"data: {json.dumps({'error': {'message': error_message}})}\n\n".encode()

    # Calculate duration
    duration_ms = int((time.time() - start_time) * 1000)

    # Calculate cost
    total_cost = calculate_openai_cost(
        total_prompt_tokens,
        total_completion_tokens,
        input_price,
        output_price,
    )

    # Record usage if we have an API key
    if api_key:
        record_api_key_usage(
            db=db,
            api_key=api_key,
            user=user,
            endpoint="/v1/chat/completions",
            model_id=model_id,
            input_tokens=total_prompt_tokens,
            output_tokens=total_completion_tokens,
            cache_creation_input_tokens=0,
            cache_read_input_tokens=0,
            total_cost=total_cost,
            response_status=response_status,
            error_message=error_message,
            duration_ms=duration_ms,
            ip_address=ip_address,
            user_agent=user_agent,
        )

    logger.info(
        f"[Completions] Stream completed | user_id={user.id} | model={model_id} | "
        f"prompt={total_prompt_tokens} | completion={total_completion_tokens} | "
        f"cost={total_cost} | duration={duration_ms}ms"
    )


async def forward_non_streaming_request(
    request_body: dict,
    user: User,
    api_key: Optional[ApiKey],
    db: Session,
    ip_address: Optional[str],
    user_agent: Optional[str],
    input_price: Decimal,
    output_price: Decimal,
) -> Response:
    """
    Forward non-streaming request to upstream and return response.
    Records usage after receiving response.
    """
    start_time = time.time()
    model_id = request_body.get("model", "unknown")

    client = get_openai_client()
    try:
        # Prepare headers with client IP forwarding
        headers = {
            "Authorization": f"Bearer {settings.OPENAI_API_KEY}",
            "Content-Type": "application/json",
        }
        if ip_address:
            headers["X-Forwarded-For"] = ip_address
            headers["X-Real-IP"] = ip_address

        response = await client.post(
            f"{settings.OPENAI_BASE_URL}/v1/chat/completions",
            json=request_body,
            headers=headers,
        )

        duration_ms = int((time.time() - start_time) * 1000)
        response_status = response.status_code
        error_message = None

        if response.status_code != 200:
            error_message = response.text[:500]
            logger.error(
                f"[Completions] Upstream error | user_id={user.id} | "
                f"status={response.status_code} | error={error_message}"
            )

            # Still record the failed request
            if api_key:
                record_api_key_usage(
                    db=db,
                    api_key=api_key,
                    user=user,
                    endpoint="/v1/chat/completions",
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
        usage = extract_usage_from_openai_response(response_data)

        # Calculate cost
        total_cost = calculate_openai_cost(
            usage["prompt_tokens"],
            usage["completion_tokens"],
            input_price,
            output_price,
        )

        # Record usage
        if api_key:
            record_api_key_usage(
                db=db,
                api_key=api_key,
                user=user,
                endpoint="/v1/chat/completions",
                model_id=model_id,
                input_tokens=usage["prompt_tokens"],
                output_tokens=usage["completion_tokens"],
                cache_creation_input_tokens=0,
                cache_read_input_tokens=0,
                total_cost=total_cost,
                response_status=response_status,
                duration_ms=duration_ms,
                ip_address=ip_address,
                user_agent=user_agent,
            )

        logger.info(
            f"[Completions] Request completed | user_id={user.id} | model={model_id} | "
            f"prompt={usage['prompt_tokens']} | completion={usage['completion_tokens']} | "
            f"cost={total_cost} | duration={duration_ms}ms"
        )

        return Response(
            content=response.content,
            status_code=response.status_code,
            headers={"Content-Type": "application/json"},
        )

    except httpx.TimeoutException as e:
        duration_ms = int((time.time() - start_time) * 1000)
        error_message = f"Request timeout: {str(e)}"
        logger.error(f"[Completions] Timeout | user_id={user.id} | error={error_message}")

        if api_key:
            record_api_key_usage(
                db=db,
                api_key=api_key,
                user=user,
                endpoint="/v1/chat/completions",
                model_id=model_id,
                response_status=504,
                error_message=error_message,
                duration_ms=duration_ms,
                ip_address=ip_address,
                user_agent=user_agent,
            )

        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail={
                "error": {"message": "Request to upstream API timed out", "type": "timeout_error"}
            },
        )

    except httpx.RequestError as e:
        duration_ms = int((time.time() - start_time) * 1000)
        error_message = f"Request error: {str(e)}"
        logger.error(f"[Completions] Request error | user_id={user.id} | error={error_message}")

        if api_key:
            record_api_key_usage(
                db=db,
                api_key=api_key,
                user=user,
                endpoint="/v1/chat/completions",
                model_id=model_id,
                response_status=502,
                error_message=error_message,
                duration_ms=duration_ms,
                ip_address=ip_address,
                user_agent=user_agent,
            )

        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={
                "error": {
                    "message": "Failed to connect to upstream API",
                    "type": "connection_error",
                }
            },
        )


@router.post("")
async def create_chat_completion(
    request: Request,
    auth_result: Tuple[User, Optional[ApiKey]] = Depends(get_user_and_api_key),
    db: Session = Depends(get_db),
):
    """
    Create a chat completion using the OpenAI API format.

    This endpoint is compatible with the OpenAI SDK and other OpenAI-compatible clients.
    It authenticates via X-Api-Key header or Authorization Bearer token,
    forwards the request to the upstream OpenAI-compatible API, and records usage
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
                "error": {
                    "type": "invalid_request_error",
                    "message": "Invalid JSON in request body",
                },
            },
        )

    model_id = request_body.get("model", "unknown")

    # Check user quota（SYSTEM key 或 claude 模型也检查订阅额度）
    if not check_user_quota(user, api_key=api_key, db=db, model_id=model_id):
        logger.warning(f"[Completions] Quota exceeded | user_id={user.id}")
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail={
                "error": {
                    "type": "insufficient_quota",
                    "message": "Your account has insufficient credits. Please recharge to continue.",
                },
            },
        )

    # Get model pricing from database
    model_id = request_body.get("model", "unknown")
    input_price, output_price = get_model_pricing(db, model_id)

    # Get client info
    ip_address, user_agent = get_client_info(request)

    # Check if streaming is requested
    is_streaming = request_body.get("stream", False)

    # Enable stream_options.include_usage for streaming to get token counts
    if is_streaming:
        if "stream_options" not in request_body:
            request_body["stream_options"] = {}
        request_body["stream_options"]["include_usage"] = True

    logger.info(
        f"[Completions] Request received | user_id={user.id} | "
        f"model={model_id} | stream={is_streaming} | "
        f"api_key_id={api_key.id if api_key else 'jwt'}"
    )

    if is_streaming:
        return StreamingResponse(
            forward_streaming_response(
                request_body, user, api_key, db, ip_address, user_agent, input_price, output_price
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
            request_body, user, api_key, db, ip_address, user_agent, input_price, output_price
        )
