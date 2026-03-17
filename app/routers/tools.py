"""
Tools Router

Provides direct tool endpoints for Electron cloud mode users.
Authentication via JWT. Charges tool usage to subscriptions/credits.

Endpoints:
    POST /api/v1/tools/web-search     — Tavily web search ($0.018 / call)
    POST /api/v1/tools/generate-image — Nano Banana image generation (variable pricing)
"""

import json
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import case, update
from sqlalchemy.orm import Session

from app.configs.tool_pricing import (
    ALLOWED_IMAGE_MODELS,
    get_image_generation_cost,
    get_tool_cost,
)
from app.core.auth_cache import invalidate_auth_cache_by_user, invalidate_subscription_cache
from app.core.logger import logger
from app.database import get_db
from app.dependencies import get_current_active_user
from app.models.tool_usage import ToolUsageLog
from app.models.user import User
from app.services.nano_banana import NanaBananaService
from app.services.subscription import deduct_from_subscriptions
from app.services.tavily import TavilySearchService
from app.services.usage import check_quota
from app.utils.cuid import generate_cuid

router = APIRouter()


# ===== Schemas =====


class WebSearchRequest(BaseModel):
    query: str
    max_results: int = 5


class WebSearchSource(BaseModel):
    title: str
    url: str
    content: str


class WebSearchResponse(BaseModel):
    answer: str | None
    sources: list[WebSearchSource]


class GenerateImageRequest(BaseModel):
    model: str
    image_size: str = "auto"
    contents: list[dict[str, Any]]
    generation_config: dict[str, Any] = Field(alias="generationConfig")

    model_config = {"populate_by_name": True}


# ===== 扣费辅助 =====


def _deduct_and_record(
    db: Session,
    user: User,
    tool_name: str,
    cost: Decimal,
    tool_input: str | None = None,
) -> None:
    """从订阅/credits 扣费并写入 ToolUsageLog"""
    remaining = deduct_from_subscriptions(db, user.id, cost)
    if remaining > Decimal("0"):
        db.execute(
            update(User)
            .where(User.id == user.id)
            .values(
                credits=case(
                    (User.credits >= remaining, User.credits - remaining),
                    else_=Decimal("0"),
                )
            )
        )
        # credits 变动，失效认证缓存
        invalidate_auth_cache_by_user(user.id)

    # 订阅扣费后失效订阅缓存，保持额度同步
    invalidate_subscription_cache(user.id)

    log = ToolUsageLog(
        id=generate_cuid(),
        userId=user.id,
        toolName=tool_name,
        toolInput=tool_input,
        cost=cost,
    )
    db.add(log)
    db.commit()

    logger.info(f"[Tools] Tool usage recorded: tool={tool_name}, cost=${cost}, user={user.id}")


# ===== Endpoints =====


@router.post("/web-search", response_model=WebSearchResponse)
async def web_search(
    req: WebSearchRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
) -> WebSearchResponse:
    """
    Electron 直连联网搜索（云端模式专用）

    计费：$0.018 / 次，从订阅额度优先扣除，不足则扣 credits。
    """
    if not check_quota(current_user, db=db):
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail="Insufficient quota",
        )

    try:
        service = TavilySearchService()
        result = await service.search(
            query=req.query,
            max_results=min(req.max_results, 10),
        )
    except Exception as e:
        logger.error(f"[Tools] web-search failed: {e}")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Search request failed: {e}",
        )

    cost = get_tool_cost("web_search_direct") or Decimal("0.018")
    _deduct_and_record(
        db,
        current_user,
        tool_name="web_search_direct",
        cost=cost,
        tool_input=req.query[:500],
    )

    return WebSearchResponse(
        answer=result.answer,
        sources=[
            WebSearchSource(title=r.title, url=r.url, content=r.content) for r in result.results
        ],
    )


@router.post("/generate-image")
async def generate_image(
    req: GenerateImageRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
) -> dict[str, Any]:
    """
    Electron 直连图片生成（云端模式专用）

    计费按 model + image_size 组合查表，从订阅额度优先扣除。
    返回原始 Gemini API 响应（含 thoughtSignature，Electron 直接用于解析和更新本地历史）。
    """
    if not check_quota(current_user, db=db):
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail="Insufficient quota",
        )

    if req.model not in ALLOWED_IMAGE_MODELS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Model '{req.model}' is not supported. Allowed: {sorted(ALLOWED_IMAGE_MODELS)}",
        )

    cost = get_image_generation_cost(req.model, req.image_size)
    if cost is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported image_size '{req.image_size}' for model '{req.model}'",
        )

    try:
        service = NanaBananaService()
        result = await service.generate_image(
            contents=req.contents,
            generation_config=req.generation_config,
            model=req.model,
        )
    except Exception as e:
        logger.error(f"[Tools] generate-image failed: model={req.model}, error={e}")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Image generation failed: {e}",
        )

    _deduct_and_record(
        db,
        current_user,
        tool_name="image_generation",
        cost=cost,
        tool_input=json.dumps({"model": req.model, "imageSize": req.image_size}),
    )

    return result.raw
