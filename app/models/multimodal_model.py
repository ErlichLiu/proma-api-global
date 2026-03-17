from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any, List, Optional

from sqlalchemy import JSON, Boolean, DateTime, Enum, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.enums import BillingUnit, MultimodalModelType

if TYPE_CHECKING:
    from app.models.model import Provider
    from app.models.speech_usage import SpeechUsageLog


class MultimodalModel(Base):
    __tablename__ = "MultimodalModel"

    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    icon: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    type: Mapped[MultimodalModelType] = mapped_column(
        Enum(MultimodalModelType, native_enum=False, length=30), nullable=False
    )

    providerId: Mapped[str] = mapped_column(
        String(50), ForeignKey("Provider.id", ondelete="CASCADE"), nullable=False, index=True
    )

    # Billing configuration
    billingUnit: Mapped[BillingUnit] = mapped_column(
        Enum(BillingUnit, native_enum=False, length=20), nullable=False
    )

    # Price per unit (for duration/quantity-based billing)
    pricePerUnit: Mapped[Optional[Decimal]] = mapped_column(Numeric(10, 6), nullable=True)

    # Token-based pricing (per 1M tokens)
    inputPricePer1M: Mapped[Optional[Decimal]] = mapped_column(Numeric(10, 4), nullable=True)
    outputPricePer1M: Mapped[Optional[Decimal]] = mapped_column(Numeric(10, 4), nullable=True)

    # Visibility
    isPublic: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    # Status
    isActive: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    sortOrder: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    # Extended configuration (JSON)
    model_metadata: Mapped[Optional[Any]] = mapped_column("metadata", JSON, nullable=True)

    createdAt: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    updatedAt: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )

    # Relationships
    provider: Mapped["Provider"] = relationship("Provider", back_populates="multimodalModels")
    speechUsageLogs: Mapped[List["SpeechUsageLog"]] = relationship(
        "SpeechUsageLog", back_populates="model"
    )
