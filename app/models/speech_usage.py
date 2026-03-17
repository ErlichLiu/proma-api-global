from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, Enum, Float, ForeignKey, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.enums import SpeechUsageStatus

if TYPE_CHECKING:
    from app.models.multimodal_model import MultimodalModel
    from app.models.user import User


class SpeechUsageLog(Base):
    __tablename__ = "SpeechUsageLog"

    id: Mapped[str] = mapped_column(String(50), primary_key=True)

    userId: Mapped[str] = mapped_column(
        String(50), ForeignKey("User.id", ondelete="CASCADE"), nullable=False, index=True
    )

    modelId: Mapped[str] = mapped_column(
        String(100),
        ForeignKey("MultimodalModel.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    # Redundant model name for query convenience
    modelName: Mapped[str] = mapped_column(String(100), nullable=False)

    # Usage metrics
    durationSeconds: Mapped[float] = mapped_column(Float, nullable=False)
    cost: Mapped[Decimal] = mapped_column(Numeric(10, 6), nullable=False)

    # Status
    status: Mapped[SpeechUsageStatus] = mapped_column(
        Enum(SpeechUsageStatus, native_enum=False, length=20), nullable=False
    )

    # Error message if failed
    errorMessage: Mapped[str | None] = mapped_column(String(500), nullable=True)

    createdAt: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)

    # Relationships
    user: Mapped["User"] = relationship("User", back_populates="speechUsageLogs")
    model: Mapped["MultimodalModel"] = relationship(
        "MultimodalModel", back_populates="speechUsageLogs"
    )
