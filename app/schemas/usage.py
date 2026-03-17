from datetime import datetime
from decimal import Decimal
from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, field_serializer


class DateFilter(str, Enum):
    TODAY = "today"
    YESTERDAY = "yesterday"
    ALL = "all"


class UsageLogItem(BaseModel):
    id: str
    modelId: str
    modelName: str
    conversationId: Optional[str] = None
    inputTokens: int
    outputTokens: int
    totalCost: Decimal
    createdAt: datetime

    class Config:
        from_attributes = True

    @field_serializer("createdAt")
    def serialize_datetime(self, value: datetime) -> str:
        return value.strftime("%Y-%m-%dT%H:%M:%SZ")


class UsageStats(BaseModel):
    totalRequests: int
    totalInputTokens: int
    totalOutputTokens: int
    totalCost: Decimal


class UsageLogResponse(BaseModel):
    items: List[UsageLogItem]
    total: int
    page: int
    pageSize: int
    stats: UsageStats


# ============================================================================
# Agent Usage (API Key Usage)
# ============================================================================


class AgentUsageLogItem(BaseModel):
    """Single agent usage log entry."""

    id: str
    apiKeyId: str
    apiKeyName: str
    endpoint: str
    modelId: Optional[str] = None
    inputTokens: int
    outputTokens: int
    cacheCreationInputTokens: int
    cacheReadInputTokens: int
    totalCost: Decimal
    responseStatus: Optional[int] = None
    durationMs: Optional[int] = None
    createdAt: datetime

    class Config:
        from_attributes = True

    @field_serializer("createdAt")
    def serialize_datetime(self, value: datetime) -> str:
        return value.strftime("%Y-%m-%dT%H:%M:%SZ")


class AgentUsageStats(BaseModel):
    """Aggregated statistics for agent usage."""

    totalRequests: int
    totalInputTokens: int
    totalOutputTokens: int
    totalCacheCreationTokens: int
    totalCacheReadTokens: int
    totalCost: Decimal
    successCount: int
    errorCount: int


class AgentUsageLogResponse(BaseModel):
    """Response for agent usage logs endpoint."""

    items: List[AgentUsageLogItem]
    total: int
    page: int
    pageSize: int
    stats: AgentUsageStats
