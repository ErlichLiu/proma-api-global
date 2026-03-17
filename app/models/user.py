from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, List, Optional

from sqlalchemy import DateTime, Enum, ForeignKey, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.enums import BillingMode, Role, SubscriptionPlan, UserStatus
from app.utils.cuid import generate_cuid

if TYPE_CHECKING:
    from app.models.api_key import ApiKey, ApiKeyUsageLog
    from app.models.conversation import Conversation
    from app.models.payment_order import PaymentOrder
    from app.models.pinned_folder import PinnedFolder
    from app.models.prompt import Prompt
    from app.models.speech_usage import SpeechUsageLog
    from app.models.subscription_order import SubscriptionOrder
    from app.models.tool_usage import ToolUsageLog
    from app.models.transaction import CreditTransaction
    from app.models.usage import UsageLog


class User(Base):
    __tablename__ = "User"

    id: Mapped[str] = mapped_column(String(30), primary_key=True, default=generate_cuid)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    image: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    passwordHash: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    role: Mapped[Role] = mapped_column(
        Enum(Role, native_enum=False, length=20), default=Role.USER, nullable=False
    )
    status: Mapped[UserStatus] = mapped_column(
        Enum(UserStatus, native_enum=False, length=20), default=UserStatus.PENDING, nullable=False
    )

    # Billing mode
    billingMode: Mapped[BillingMode] = mapped_column(
        Enum(BillingMode, native_enum=False, length=20), default=BillingMode.PREPAID, nullable=False
    )

    # Prepaid mode fields
    credits: Mapped[Decimal] = mapped_column(
        Numeric(10, 4), default=Decimal("0.0000"), nullable=False
    )
    creditsExpiresAt: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    # Subscription mode fields
    subscriptionPlan: Mapped[Optional[SubscriptionPlan]] = mapped_column(
        Enum(SubscriptionPlan, native_enum=False, length=20), nullable=True
    )
    subscriptionExpiresAt: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    # Usage quota (in USD)
    monthlyQuota: Mapped[Decimal] = mapped_column(
        Numeric(10, 4), default=Decimal("0.0000"), nullable=False
    )
    usedQuotaMonthly: Mapped[Decimal] = mapped_column(
        Numeric(10, 4), default=Decimal("0.0000"), nullable=False
    )
    usedQuota: Mapped[Decimal] = mapped_column(
        Numeric(10, 4), default=Decimal("0.0000"), nullable=False
    )
    quotaResetAt: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    # VIP discount
    discountLevel: Mapped[int] = mapped_column(default=0, nullable=False)
    vipVerifiedAt: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    vipSourceKey: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)

    # Welcome bonus
    hasReceivedWelcomeBonus: Mapped[bool] = mapped_column(default=False, nullable=False)

    # Default prompt
    defaultPromptId: Mapped[Optional[str]] = mapped_column(
        String(30), ForeignKey("Prompt.id", ondelete="SET NULL"), nullable=True
    )

    # Timestamps
    createdAt: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    updatedAt: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )
    lastLoginAt: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    # Relationships
    accounts: Mapped[List["Account"]] = relationship(
        "Account", back_populates="user", cascade="all, delete-orphan"
    )
    conversations: Mapped[List["Conversation"]] = relationship(
        "Conversation", back_populates="user", cascade="all, delete-orphan"
    )
    prompts: Mapped[List["Prompt"]] = relationship(
        "Prompt", back_populates="user", foreign_keys="Prompt.userId", cascade="all, delete-orphan"
    )
    defaultPrompt: Mapped[Optional["Prompt"]] = relationship(
        "Prompt", foreign_keys=[defaultPromptId]
    )
    usageLogs: Mapped[List["UsageLog"]] = relationship(
        "UsageLog", back_populates="user", cascade="all, delete-orphan"
    )
    creditTransactions: Mapped[List["CreditTransaction"]] = relationship(
        "CreditTransaction", back_populates="user", cascade="all, delete-orphan"
    )
    paymentOrders: Mapped[List["PaymentOrder"]] = relationship(
        "PaymentOrder", back_populates="user", cascade="all, delete-orphan"
    )
    speechUsageLogs: Mapped[List["SpeechUsageLog"]] = relationship(
        "SpeechUsageLog", back_populates="user", cascade="all, delete-orphan"
    )
    pinnedFolders: Mapped[List["PinnedFolder"]] = relationship(
        "PinnedFolder", back_populates="user", cascade="all, delete-orphan"
    )
    toolUsageLogs: Mapped[List["ToolUsageLog"]] = relationship(
        "ToolUsageLog", back_populates="user", cascade="all, delete-orphan"
    )
    apiKeys: Mapped[List["ApiKey"]] = relationship(
        "ApiKey", back_populates="user", cascade="all, delete-orphan"
    )
    apiKeyUsageLogs: Mapped[List["ApiKeyUsageLog"]] = relationship(
        "ApiKeyUsageLog", back_populates="user", cascade="all, delete-orphan"
    )
    subscriptionOrders: Mapped[List["SubscriptionOrder"]] = relationship(
        "SubscriptionOrder", back_populates="user", cascade="all, delete-orphan"
    )


class Account(Base):
    __tablename__ = "Account"

    id: Mapped[str] = mapped_column(String(30), primary_key=True, default=generate_cuid)
    userId: Mapped[str] = mapped_column(
        String(30), ForeignKey("User.id", ondelete="CASCADE"), nullable=False
    )
    type: Mapped[str] = mapped_column(String(50), nullable=False)
    provider: Mapped[str] = mapped_column(String(50), nullable=False)
    providerAccountId: Mapped[str] = mapped_column(String(255), nullable=False)
    refresh_token: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    access_token: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    expires_at: Mapped[Optional[int]] = mapped_column(nullable=True)
    token_type: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    scope: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    id_token: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    session_state: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Relationships
    user: Mapped["User"] = relationship("User", back_populates="accounts")
