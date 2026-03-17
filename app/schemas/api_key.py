from datetime import datetime
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, Field

from app.models.enums import ApiKeyStatus, ApiKeyType

# ============================================================================
# API Key Schemas
# ============================================================================


class ApiKeyCreate(BaseModel):
    """Schema for creating a new custom API key."""

    name: str = Field(..., min_length=1, max_length=100)
    description: Optional[str] = None
    expiresAt: Optional[datetime] = None


class ApiKeyResponse(BaseModel):
    """Schema for API key response (includes the actual key for user management)."""

    id: str
    name: str
    description: Optional[str] = None
    key: str  # Full key for copy functionality
    type: ApiKeyType
    status: ApiKeyStatus
    expiresAt: Optional[datetime] = None
    lastUsedAt: Optional[datetime] = None
    totalCost: Decimal
    requestCount: int
    createdAt: datetime
    updatedAt: datetime

    class Config:
        from_attributes = True


class ApiKeyCreateResponse(BaseModel):
    """Schema for API key creation response (includes the actual key, shown only once)."""

    id: str
    name: str
    description: Optional[str] = None
    key: str  # Only returned on creation
    type: ApiKeyType
    status: ApiKeyStatus
    expiresAt: Optional[datetime] = None
    createdAt: datetime

    class Config:
        from_attributes = True


class ApiKeyUpdate(BaseModel):
    """Schema for updating an API key."""

    name: Optional[str] = Field(None, min_length=1, max_length=100)
    description: Optional[str] = None
    status: Optional[ApiKeyStatus] = None


class SystemApiKeyResponse(BaseModel):
    """Schema for system API key response (for Electron app)."""

    id: str
    key: str
    name: str
    type: ApiKeyType
    status: ApiKeyStatus
    createdAt: datetime

    class Config:
        from_attributes = True


# ============================================================================
# API Key Usage Log Schemas
# ============================================================================


class ApiKeyUsageLogResponse(BaseModel):
    """Schema for API key usage log response."""

    id: str
    apiKeyId: str
    endpoint: str
    modelId: Optional[str] = None
    inputTokens: int
    outputTokens: int
    cacheCreationInputTokens: int
    cacheReadInputTokens: int
    totalCost: Decimal
    responseStatus: Optional[int] = None
    errorMessage: Optional[str] = None
    durationMs: Optional[int] = None
    ipAddress: Optional[str] = None
    createdAt: datetime

    class Config:
        from_attributes = True


class ApiKeyUsageStats(BaseModel):
    """Schema for API key usage statistics."""

    totalRequests: int
    totalCost: Decimal
    totalInputTokens: int
    totalOutputTokens: int
    totalCacheCreationTokens: int
    totalCacheReadTokens: int
    successCount: int
    errorCount: int
