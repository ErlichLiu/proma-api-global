from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Optional

from sqlalchemy import DateTime, ForeignKey, Integer, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.utils.cuid import generate_cuid

if TYPE_CHECKING:
    from app.models.model import Model
    from app.models.user import User


class UsageLog(Base):
    __tablename__ = "UsageLog"

    id: Mapped[str] = mapped_column(String(30), primary_key=True, default=generate_cuid)
    userId: Mapped[str] = mapped_column(
        String(30), ForeignKey("User.id", ondelete="CASCADE"), nullable=False, index=True
    )
    modelId: Mapped[str] = mapped_column(
        String(100), ForeignKey("Model.id", ondelete="CASCADE"), nullable=False, index=True
    )
    conversationId: Mapped[Optional[str]] = mapped_column(String(30), nullable=True, index=True)

    # Token counts
    inputTokens: Mapped[int] = mapped_column(Integer, nullable=False)
    outputTokens: Mapped[int] = mapped_column(Integer, nullable=False)

    # Total cost (USD)
    totalCost: Mapped[Decimal] = mapped_column(Numeric(10, 6), nullable=False)

    createdAt: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, nullable=False, index=True
    )

    # Relationships
    user: Mapped["User"] = relationship("User", back_populates="usageLogs")
    model: Mapped["Model"] = relationship("Model", back_populates="usageLogs")
