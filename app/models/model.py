from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any, List, Optional

from sqlalchemy import JSON, Boolean, DateTime, Enum, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.enums import ReasoningType

if TYPE_CHECKING:
    from app.models.multimodal_model import MultimodalModel
    from app.models.usage import UsageLog


class Provider(Base):
    __tablename__ = "Provider"

    id: Mapped[str] = mapped_column(String(50), primary_key=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    logo: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    isActive: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    sortOrder: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    createdAt: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    updatedAt: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )

    # Relationships
    models: Mapped[List["Model"]] = relationship(
        "Model", back_populates="provider", cascade="all, delete-orphan"
    )
    multimodalModels: Mapped[List["MultimodalModel"]] = relationship(
        "MultimodalModel", back_populates="provider", cascade="all, delete-orphan"
    )


class Model(Base):
    __tablename__ = "Model"

    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    icon: Mapped[str] = mapped_column(Text, nullable=False)
    providerId: Mapped[str] = mapped_column(
        String(50), ForeignKey("Provider.id", ondelete="CASCADE"), nullable=False, index=True
    )

    # Pricing (per 1M tokens)
    inputPricePer1M: Mapped[Decimal] = mapped_column(
        Numeric(10, 4), default=Decimal("0.0000"), nullable=False
    )
    outputPricePer1M: Mapped[Decimal] = mapped_column(
        Numeric(10, 4), default=Decimal("0.0000"), nullable=False
    )
    # Cache pricing (for Anthropic Prompt Caching)
    cacheCreationPricePer1M: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(10, 4), nullable=True
    )
    cacheReadPricePer1M: Mapped[Optional[Decimal]] = mapped_column(Numeric(10, 4), nullable=True)

    # Reasoning capabilities
    supportsReasoning: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    reasoningType: Mapped[Optional[ReasoningType]] = mapped_column(
        Enum(ReasoningType, native_enum=False, length=30), nullable=True
    )

    # Visibility
    isPublic: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    # Context configuration (optional)
    contextWindow: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    maxInputTokens: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    maxOutputTokens: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    # Extended configuration (JSON)
    # Note: Use model_metadata as Python attr name because 'metadata' is reserved in SQLAlchemy
    model_metadata: Mapped[Optional[Any]] = mapped_column("metadata", JSON, nullable=True)

    # Status
    isActive: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    sortOrder: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    createdAt: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    updatedAt: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )

    # Relationships
    provider: Mapped["Provider"] = relationship("Provider", back_populates="models")
    usageLogs: Mapped[List["UsageLog"]] = relationship("UsageLog", back_populates="model")
