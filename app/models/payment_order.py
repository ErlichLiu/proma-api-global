from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Optional

from sqlalchemy import DateTime, Enum, ForeignKey, Integer, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.enums import PaymentChannel, PaymentStatus
from app.utils.cuid import generate_cuid

if TYPE_CHECKING:
    from app.models.user import User


class PaymentOrder(Base):
    __tablename__ = "PaymentOrder"

    id: Mapped[str] = mapped_column(String(30), primary_key=True, default=generate_cuid)
    userId: Mapped[str] = mapped_column(
        String(30), ForeignKey("User.id", ondelete="CASCADE"), nullable=False, index=True
    )

    # Order info
    orderNo: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    amount: Mapped[int] = mapped_column(Integer, nullable=False)  # in cents
    credits: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    tier: Mapped[str] = mapped_column(String(20), nullable=False)

    # Payment channel
    paymentChannel: Mapped[PaymentChannel] = mapped_column(
        Enum(PaymentChannel, native_enum=False, length=20), nullable=False
    )

    # External info
    externalOrderId: Mapped[Optional[str]] = mapped_column(String(128), nullable=True, index=True)

    # Status
    status: Mapped[PaymentStatus] = mapped_column(
        Enum(PaymentStatus, native_enum=False, length=20),
        default=PaymentStatus.PENDING,
        nullable=False,
    )

    # Timestamps
    createdAt: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, nullable=False, index=True
    )
    paidAt: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    completedAt: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    expiresAt: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    # Relationships
    user: Mapped["User"] = relationship("User", back_populates="paymentOrders")
