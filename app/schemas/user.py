from datetime import datetime
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel

from app.models.enums import BillingMode, Role, SubscriptionPlan, UserStatus


class UserResponse(BaseModel):
    id: str
    email: str
    name: Optional[str] = None
    image: Optional[str] = None
    role: Role
    status: UserStatus
    billingMode: BillingMode
    credits: Decimal
    monthlyQuota: Decimal
    usedQuotaMonthly: Decimal
    usedQuota: Decimal
    discountLevel: int = 0
    vipVerifiedAt: Optional[datetime] = None
    createdAt: datetime

    class Config:
        from_attributes = True


class UserUpdate(BaseModel):
    name: Optional[str] = None
    image: Optional[str] = None
    defaultPromptId: Optional[str] = None


class BillingInfo(BaseModel):
    billingMode: BillingMode
    credits: Decimal
    monthlyQuota: Decimal
    usedQuotaMonthly: Decimal
    usedQuota: Decimal
    creditsExpiresAt: Optional[datetime] = None
    subscriptionPlan: Optional[SubscriptionPlan] = None
    subscriptionExpiresAt: Optional[datetime] = None
    quotaResetAt: Optional[datetime] = None
    discountLevel: int = 0
    # 订阅额度汇总
    subscriptionQuotaTotal: Decimal = Decimal("0")
    subscriptionQuotaUsed: Decimal = Decimal("0")
    subscriptionQuotaRemaining: Decimal = Decimal("0")
    hasActiveSubscription: bool = False

    class Config:
        from_attributes = True


class AdminUserUpdate(BaseModel):
    name: Optional[str] = None
    role: Optional[Role] = None
    status: Optional[UserStatus] = None
    billingMode: Optional[BillingMode] = None
    credits: Optional[Decimal] = None
    monthlyQuota: Optional[Decimal] = None
