from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, List, Optional

from sqlalchemy import DateTime, Enum, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.enums import ApiKeyStatus, ApiKeyType
from app.utils.cuid import generate_cuid

if TYPE_CHECKING:
    from app.models.user import User


class ApiKey(Base):
    """
    API Key for authenticating API requests.

    Types:
    - SYSTEM: Auto-generated for internal use (e.g., Electron Agent), not visible to users
    - CUSTOM: User-created keys that can be managed through the UI
    """

    __tablename__ = "ApiKey"

    id: Mapped[str] = mapped_column(String(30), primary_key=True, default=generate_cuid)
    userId: Mapped[str] = mapped_column(
        String(30), ForeignKey("User.id", ondelete="CASCADE"), nullable=False, index=True
    )

    # Key identification
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    key: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)

    # Type and status
    type: Mapped[ApiKeyType] = mapped_column(
        Enum(ApiKeyType, native_enum=False, length=20), default=ApiKeyType.CUSTOM, nullable=False
    )
    status: Mapped[ApiKeyStatus] = mapped_column(
        Enum(ApiKeyStatus, native_enum=False, length=20),
        default=ApiKeyStatus.ACTIVE,
        nullable=False,
    )

    # Expiration
    expiresAt: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    # Usage statistics
    lastUsedAt: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    totalCost: Mapped[Decimal] = mapped_column(
        Numeric(10, 6), default=Decimal("0.000000"), nullable=False
    )
    requestCount: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    # Timestamps
    createdAt: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    updatedAt: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )

    # Relationships
    user: Mapped["User"] = relationship("User", back_populates="apiKeys")
    usageLogs: Mapped[List["ApiKeyUsageLog"]] = relationship(
        "ApiKeyUsageLog", back_populates="apiKey", cascade="all, delete-orphan"
    )


class ApiKeyUsageLog(Base):
    """
    Log entry for API Key usage.
    Records each API call made with an API Key for auditing and billing.
    """

    __tablename__ = "ApiKeyUsageLog"

    id: Mapped[str] = mapped_column(String(30), primary_key=True, default=generate_cuid)
    apiKeyId: Mapped[str] = mapped_column(
        String(30), ForeignKey("ApiKey.id", ondelete="CASCADE"), nullable=False, index=True
    )
    userId: Mapped[str] = mapped_column(
        String(30), ForeignKey("User.id", ondelete="CASCADE"), nullable=False, index=True
    )

    # Request details
    endpoint: Mapped[str] = mapped_column(String(100), nullable=False)
    modelId: Mapped[Optional[str]] = mapped_column(String(100), nullable=True, index=True)

    # Token usage
    inputTokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    outputTokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    # Cache tokens (Anthropic prompt caching)
    cacheCreationInputTokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    cacheReadInputTokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    # Cost
    totalCost: Mapped[Decimal] = mapped_column(
        Numeric(10, 6), default=Decimal("0.000000"), nullable=False
    )

    # Request/Response details (optional, for debugging)
    requestBody: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    responseStatus: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    errorMessage: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    durationMs: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    # Client info
    ipAddress: Mapped[Optional[str]] = mapped_column(String(45), nullable=True)
    userAgent: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)

    # Timestamp
    createdAt: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, nullable=False, index=True
    )

    # Relationships
    apiKey: Mapped["ApiKey"] = relationship("ApiKey", back_populates="usageLogs")
    user: Mapped["User"] = relationship("User", back_populates="apiKeyUsageLogs")
