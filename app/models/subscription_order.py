from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Optional

from sqlalchemy import DateTime, Enum, ForeignKey, Integer, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.enums import PaymentChannel, SubscriptionOrderStatus
from app.utils.cuid import generate_cuid

if TYPE_CHECKING:
    from app.models.user import User


class SubscriptionOrder(Base):
    __tablename__ = "SubscriptionOrder"

    id: Mapped[str] = mapped_column(String(30), primary_key=True, default=generate_cuid)
    userId: Mapped[str] = mapped_column(
        String(30), ForeignKey("User.id", ondelete="CASCADE"), nullable=False, index=True
    )

    # 订阅档位
    tier: Mapped[str] = mapped_column(String(20), nullable=False)  # lite/standard/pro/max
    tierName: Mapped[str] = mapped_column(String(50), nullable=False)  # Lite/Standard/Pro/Max

    # 额度（USD）
    quota: Mapped[Decimal] = mapped_column(Numeric(10, 4), nullable=False)
    usedQuota: Mapped[Decimal] = mapped_column(
        Numeric(10, 4), default=Decimal("0.0000"), nullable=False
    )

    # 支付信息
    orderNo: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    amount: Mapped[int] = mapped_column(Integer, nullable=False)  # CNY in 分
    paymentChannel: Mapped[PaymentChannel] = mapped_column(
        Enum(PaymentChannel, native_enum=False, length=20), nullable=False
    )
    externalOrderId: Mapped[Optional[str]] = mapped_column(String(128), nullable=True, index=True)

    # 状态
    status: Mapped[SubscriptionOrderStatus] = mapped_column(
        Enum(SubscriptionOrderStatus, native_enum=False, length=20),
        default=SubscriptionOrderStatus.PENDING,
        nullable=False,
        index=True,
    )

    # 时间
    startAt: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    expiresAt: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)
    paidAt: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    createdAt: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, nullable=False, index=True
    )
    updatedAt: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )

    # Relationships
    user: Mapped["User"] = relationship("User", back_populates="subscriptionOrders")
