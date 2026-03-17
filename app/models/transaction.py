from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Optional

from sqlalchemy import DateTime, Enum, ForeignKey, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.enums import PaymentChannel, TransactionStatus, TransactionType
from app.utils.cuid import generate_cuid

if TYPE_CHECKING:
    from app.models.user import User


class CreditTransaction(Base):
    __tablename__ = "CreditTransaction"

    id: Mapped[str] = mapped_column(String(30), primary_key=True, default=generate_cuid)
    userId: Mapped[str] = mapped_column(
        String(30), ForeignKey("User.id", ondelete="CASCADE"), nullable=False, index=True
    )

    type: Mapped[TransactionType] = mapped_column(
        Enum(TransactionType, native_enum=False, length=20), nullable=False
    )
    status: Mapped[TransactionStatus] = mapped_column(
        Enum(TransactionStatus, native_enum=False, length=20),
        default=TransactionStatus.PENDING,
        nullable=False,
    )
    paymentChannel: Mapped[Optional[PaymentChannel]] = mapped_column(
        Enum(PaymentChannel, native_enum=False, length=20), nullable=True
    )

    amount: Mapped[Decimal] = mapped_column(Numeric(10, 4), nullable=False)
    balanceBefore: Mapped[Decimal] = mapped_column(Numeric(10, 4), nullable=False)
    balanceAfter: Mapped[Decimal] = mapped_column(Numeric(10, 4), nullable=False)

    # Transfer related
    sourceApiKey: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)

    # External order info
    externalOrderId: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, index=True)

    # Remark
    remark: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    createdAt: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, nullable=False, index=True
    )
    updatedAt: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )

    # Relationships
    user: Mapped["User"] = relationship("User", back_populates="creditTransactions")
