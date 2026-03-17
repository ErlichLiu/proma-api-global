from datetime import datetime, timedelta
from decimal import Decimal
from typing import List, Optional

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, field_serializer
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from app.database import get_db
from app.dependencies import get_current_active_user
from app.models.api_key import ApiKeyUsageLog
from app.models.enums import SpeechUsageStatus
from app.models.speech_usage import SpeechUsageLog
from app.models.tool_usage import ToolUsageLog
from app.models.usage import UsageLog
from app.models.user import User
from app.schemas.usage import (
    AgentUsageLogItem,
    AgentUsageLogResponse,
    AgentUsageStats,
    DateFilter,
    UsageLogItem,
    UsageLogResponse,
    UsageStats,
)

router = APIRouter()


# Speech Usage Response Models
class SpeechUsageLogItem(BaseModel):
    id: str
    modelId: Optional[str]
    modelName: str
    durationSeconds: float
    cost: Decimal
    status: str
    errorMessage: Optional[str]
    createdAt: datetime

    class Config:
        from_attributes = True

    @field_serializer("createdAt")
    def serialize_datetime(self, value: datetime) -> str:
        return value.strftime("%Y-%m-%dT%H:%M:%SZ")


class SpeechUsageStats(BaseModel):
    totalRequests: int
    successfulRequests: int
    failedRequests: int
    totalDurationSeconds: float
    totalCost: Decimal


class SpeechUsageLogResponse(BaseModel):
    items: List[SpeechUsageLogItem]
    total: int
    page: int
    pageSize: int
    stats: SpeechUsageStats


# Tool Usage Response Models
class ToolUsageLogItem(BaseModel):
    id: str
    toolName: str
    toolInput: Optional[str]
    conversationId: Optional[str]
    cost: Decimal
    createdAt: datetime

    class Config:
        from_attributes = True

    @field_serializer("createdAt")
    def serialize_datetime(self, value: datetime) -> str:
        return value.strftime("%Y-%m-%dT%H:%M:%SZ")


class ToolUsageStats(BaseModel):
    totalRequests: int
    totalCost: Decimal


class ToolUsageLogResponse(BaseModel):
    items: List[ToolUsageLogItem]
    total: int
    page: int
    pageSize: int
    stats: ToolUsageStats


def get_date_range(date_filter: DateFilter) -> tuple[datetime | None, datetime | None]:
    """Get date range based on filter (China timezone UTC+8)"""
    if date_filter == DateFilter.ALL:
        return None, None

    # Get current time in UTC+8
    now = datetime.utcnow() + timedelta(hours=8)
    today_start = datetime(now.year, now.month, now.day)

    if date_filter == DateFilter.TODAY:
        start = today_start - timedelta(hours=8)  # Convert back to UTC
        end = start + timedelta(days=1)
    else:  # YESTERDAY
        start = today_start - timedelta(days=1) - timedelta(hours=8)
        end = today_start - timedelta(hours=8)

    return start, end


@router.get("/usage", response_model=UsageLogResponse)
async def get_my_usage(
    date_filter: DateFilter = Query(default=DateFilter.ALL),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """Get current user's usage logs"""
    # Build base query
    base_query = db.query(UsageLog).filter(UsageLog.userId == current_user.id)

    # Apply date filter
    start_date, end_date = get_date_range(date_filter)
    if start_date and end_date:
        base_query = base_query.filter(
            UsageLog.createdAt >= start_date, UsageLog.createdAt < end_date
        )

    # Get total count
    total = base_query.count()

    # Get paginated items with model info
    items = (
        base_query.options(joinedload(UsageLog.model))
        .order_by(UsageLog.createdAt.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

    # Get stats
    stats_query = db.query(
        func.count(UsageLog.id).label("totalRequests"),
        func.coalesce(func.sum(UsageLog.inputTokens), 0).label("totalInputTokens"),
        func.coalesce(func.sum(UsageLog.outputTokens), 0).label("totalOutputTokens"),
        func.coalesce(func.sum(UsageLog.totalCost), Decimal("0")).label("totalCost"),
    ).filter(UsageLog.userId == current_user.id)

    if start_date and end_date:
        stats_query = stats_query.filter(
            UsageLog.createdAt >= start_date, UsageLog.createdAt < end_date
        )

    stats_result = stats_query.first()

    # Build response
    usage_items = [
        UsageLogItem(
            id=item.id,
            modelId=item.modelId,
            modelName=item.model.name if item.model else item.modelId,
            conversationId=item.conversationId,
            inputTokens=item.inputTokens,
            outputTokens=item.outputTokens,
            totalCost=item.totalCost,
            createdAt=item.createdAt,
        )
        for item in items
    ]

    return UsageLogResponse(
        items=usage_items,
        total=total,
        page=page,
        pageSize=page_size,
        stats=UsageStats(
            totalRequests=stats_result.totalRequests or 0,
            totalInputTokens=stats_result.totalInputTokens or 0,
            totalOutputTokens=stats_result.totalOutputTokens or 0,
            totalCost=stats_result.totalCost or Decimal("0"),
        ),
    )


@router.get("/speech-usage", response_model=SpeechUsageLogResponse)
async def get_my_speech_usage(
    date_filter: DateFilter = Query(default=DateFilter.ALL),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """Get current user's speech usage logs"""
    # Build base query
    base_query = db.query(SpeechUsageLog).filter(SpeechUsageLog.userId == current_user.id)

    # Apply date filter
    start_date, end_date = get_date_range(date_filter)
    if start_date and end_date:
        base_query = base_query.filter(
            SpeechUsageLog.createdAt >= start_date, SpeechUsageLog.createdAt < end_date
        )

    # Get total count
    total = base_query.count()

    # Get paginated items
    items = (
        base_query.order_by(SpeechUsageLog.createdAt.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

    # Get stats - total
    stats_query = db.query(
        func.count(SpeechUsageLog.id).label("totalRequests"),
        func.coalesce(func.sum(SpeechUsageLog.durationSeconds), 0.0).label("totalDurationSeconds"),
        func.coalesce(func.sum(SpeechUsageLog.cost), Decimal("0")).label("totalCost"),
    ).filter(SpeechUsageLog.userId == current_user.id)

    if start_date and end_date:
        stats_query = stats_query.filter(
            SpeechUsageLog.createdAt >= start_date, SpeechUsageLog.createdAt < end_date
        )

    stats_result = stats_query.first()

    # Get success/fail counts
    success_count = base_query.filter(SpeechUsageLog.status == SpeechUsageStatus.SUCCESS).count()
    fail_count = base_query.filter(SpeechUsageLog.status == SpeechUsageStatus.FAILED).count()

    # Build response
    usage_items = [
        SpeechUsageLogItem(
            id=item.id,
            modelId=item.modelId,
            modelName=item.modelName,
            durationSeconds=item.durationSeconds,
            cost=item.cost,
            status=item.status.value,
            errorMessage=item.errorMessage,
            createdAt=item.createdAt,
        )
        for item in items
    ]

    return SpeechUsageLogResponse(
        items=usage_items,
        total=total,
        page=page,
        pageSize=page_size,
        stats=SpeechUsageStats(
            totalRequests=stats_result.totalRequests or 0,
            successfulRequests=success_count,
            failedRequests=fail_count,
            totalDurationSeconds=float(stats_result.totalDurationSeconds or 0),
            totalCost=stats_result.totalCost or Decimal("0"),
        ),
    )


@router.get("/tool-usage", response_model=ToolUsageLogResponse)
async def get_my_tool_usage(
    date_filter: DateFilter = Query(default=DateFilter.ALL),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """Get current user's tool usage logs"""
    # Build base query
    base_query = db.query(ToolUsageLog).filter(ToolUsageLog.userId == current_user.id)

    # Apply date filter
    start_date, end_date = get_date_range(date_filter)
    if start_date and end_date:
        base_query = base_query.filter(
            ToolUsageLog.createdAt >= start_date, ToolUsageLog.createdAt < end_date
        )

    # Get total count
    total = base_query.count()

    # Get paginated items
    items = (
        base_query.order_by(ToolUsageLog.createdAt.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

    # Get stats
    stats_query = db.query(
        func.count(ToolUsageLog.id).label("totalRequests"),
        func.coalesce(func.sum(ToolUsageLog.cost), Decimal("0")).label("totalCost"),
    ).filter(ToolUsageLog.userId == current_user.id)

    if start_date and end_date:
        stats_query = stats_query.filter(
            ToolUsageLog.createdAt >= start_date, ToolUsageLog.createdAt < end_date
        )

    stats_result = stats_query.first()

    # Build response
    usage_items = [
        ToolUsageLogItem(
            id=item.id,
            toolName=item.toolName,
            toolInput=item.toolInput,
            conversationId=item.conversationId,
            cost=item.cost,
            createdAt=item.createdAt,
        )
        for item in items
    ]

    return ToolUsageLogResponse(
        items=usage_items,
        total=total,
        page=page,
        pageSize=page_size,
        stats=ToolUsageStats(
            totalRequests=stats_result.totalRequests or 0,
            totalCost=stats_result.totalCost or Decimal("0"),
        ),
    )


@router.get("/agent-usage", response_model=AgentUsageLogResponse)
async def get_my_agent_usage(
    date_filter: DateFilter = Query(default=DateFilter.ALL),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """Get current user's agent (API Key) usage logs"""
    # Build base query
    base_query = db.query(ApiKeyUsageLog).filter(ApiKeyUsageLog.userId == current_user.id)

    # Apply date filter
    start_date, end_date = get_date_range(date_filter)
    if start_date and end_date:
        base_query = base_query.filter(
            ApiKeyUsageLog.createdAt >= start_date, ApiKeyUsageLog.createdAt < end_date
        )

    # Get total count
    total = base_query.count()

    # Get paginated items with API key info
    items = (
        base_query.options(joinedload(ApiKeyUsageLog.apiKey))
        .order_by(ApiKeyUsageLog.createdAt.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

    # Get stats
    stats_query = db.query(
        func.count(ApiKeyUsageLog.id).label("totalRequests"),
        func.coalesce(func.sum(ApiKeyUsageLog.inputTokens), 0).label("totalInputTokens"),
        func.coalesce(func.sum(ApiKeyUsageLog.outputTokens), 0).label("totalOutputTokens"),
        func.coalesce(func.sum(ApiKeyUsageLog.cacheCreationInputTokens), 0).label(
            "totalCacheCreationTokens"
        ),
        func.coalesce(func.sum(ApiKeyUsageLog.cacheReadInputTokens), 0).label(
            "totalCacheReadTokens"
        ),
        func.coalesce(func.sum(ApiKeyUsageLog.totalCost), Decimal("0")).label("totalCost"),
    ).filter(ApiKeyUsageLog.userId == current_user.id)

    if start_date and end_date:
        stats_query = stats_query.filter(
            ApiKeyUsageLog.createdAt >= start_date, ApiKeyUsageLog.createdAt < end_date
        )

    stats_result = stats_query.first()

    # Get success/error counts (success = responseStatus 2xx)
    success_count = base_query.filter(
        ApiKeyUsageLog.responseStatus >= 200, ApiKeyUsageLog.responseStatus < 300
    ).count()
    error_count = base_query.filter(
        (ApiKeyUsageLog.responseStatus < 200) | (ApiKeyUsageLog.responseStatus >= 300)
    ).count()

    # Build response
    usage_items = [
        AgentUsageLogItem(
            id=item.id,
            apiKeyId=item.apiKeyId,
            apiKeyName=item.apiKey.name if item.apiKey else "Unknown",
            endpoint=item.endpoint,
            modelId=item.modelId,
            inputTokens=item.inputTokens,
            outputTokens=item.outputTokens,
            cacheCreationInputTokens=item.cacheCreationInputTokens,
            cacheReadInputTokens=item.cacheReadInputTokens,
            totalCost=item.totalCost,
            responseStatus=item.responseStatus,
            durationMs=item.durationMs,
            createdAt=item.createdAt,
        )
        for item in items
    ]

    return AgentUsageLogResponse(
        items=usage_items,
        total=total,
        page=page,
        pageSize=page_size,
        stats=AgentUsageStats(
            totalRequests=stats_result.totalRequests or 0,
            totalInputTokens=stats_result.totalInputTokens or 0,
            totalOutputTokens=stats_result.totalOutputTokens or 0,
            totalCacheCreationTokens=stats_result.totalCacheCreationTokens or 0,
            totalCacheReadTokens=stats_result.totalCacheReadTokens or 0,
            totalCost=stats_result.totalCost or Decimal("0"),
            successCount=success_count,
            errorCount=error_count,
        ),
    )
