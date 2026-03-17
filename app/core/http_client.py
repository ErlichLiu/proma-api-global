"""
全局 httpx 连接池管理。

为上游 API（Anthropic / OpenAI）提供复用的 AsyncClient，
避免每次请求都新建 TCP + TLS 连接，显著降低 Agent 模式延迟。
"""

from typing import Optional

import httpx

from app.core.logger import logger

# ---------------------------------------------------------------------------
# Anthropic upstream client（/v1/messages 转发）
# ---------------------------------------------------------------------------
_anthropic_client: Optional[httpx.AsyncClient] = None


def get_anthropic_client() -> httpx.AsyncClient:
    """获取或创建 Anthropic 上游的全局 httpx 客户端（连接池复用）。"""
    global _anthropic_client
    if _anthropic_client is None:
        _anthropic_client = httpx.AsyncClient(
            timeout=300.0,
            limits=httpx.Limits(
                max_connections=20,
                max_keepalive_connections=10,
                keepalive_expiry=120.0,
            ),
        )
        logger.info("[HttpClient] Anthropic upstream client created")
    return _anthropic_client


# ---------------------------------------------------------------------------
# OpenAI upstream client（/v1/chat/completions 转发）
# ---------------------------------------------------------------------------
_openai_client: Optional[httpx.AsyncClient] = None


def get_openai_client() -> httpx.AsyncClient:
    """获取或创建 OpenAI 上游的全局 httpx 客户端（连接池复用）。"""
    global _openai_client
    if _openai_client is None:
        _openai_client = httpx.AsyncClient(
            timeout=300.0,
            limits=httpx.Limits(
                max_connections=20,
                max_keepalive_connections=10,
                keepalive_expiry=120.0,
            ),
        )
        logger.info("[HttpClient] OpenAI upstream client created")
    return _openai_client


# ---------------------------------------------------------------------------
# 生命周期管理
# ---------------------------------------------------------------------------
async def close_upstream_clients() -> None:
    """关闭所有上游全局客户端。应在 FastAPI lifespan shutdown 阶段调用。"""
    global _anthropic_client, _openai_client

    if _anthropic_client is not None:
        await _anthropic_client.aclose()
        _anthropic_client = None
        logger.info("[HttpClient] Anthropic upstream client closed")

    if _openai_client is not None:
        await _openai_client.aclose()
        _openai_client = None
        logger.info("[HttpClient] OpenAI upstream client closed")
