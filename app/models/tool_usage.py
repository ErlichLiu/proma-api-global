"""
Tool Usage Log Model

Tracks tool call usage for billing and analytics.
Each record represents a single tool invocation.
"""

from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Optional

from sqlalchemy import DateTime, ForeignKey, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.utils.cuid import generate_cuid

if TYPE_CHECKING:
    from app.models.user import User


class ToolUsageLog(Base):
    """Tool call usage record"""

    __tablename__ = "ToolUsageLog"

    id: Mapped[str] = mapped_column(String(30), primary_key=True, default=generate_cuid)
    userId: Mapped[str] = mapped_column(
        String(30), ForeignKey("User.id", ondelete="CASCADE"), nullable=False, index=True
    )
    conversationId: Mapped[Optional[str]] = mapped_column(String(30), nullable=True, index=True)

    # Tool information
    toolName: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    toolInput: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # JSON string of input

    # Cost (USD)
    cost: Mapped[Decimal] = mapped_column(Numeric(10, 4), nullable=False)

    createdAt: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, nullable=False, index=True
    )

    # Relationships
    user: Mapped["User"] = relationship("User", back_populates="toolUsageLogs")
