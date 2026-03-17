from datetime import datetime
from decimal import Decimal
from typing import Literal, Optional

from pydantic import BaseModel


class SubscriptionTierItem(BaseModel):
    id: str  # lite/standard/pro/max
    name: str  # Lite/Standard/Pro/Max
    quota_usd: float  # 额度 (USD)
    amount_cny: int  # 价格 (分)


class SubscriptionTiersResponse(BaseModel):
    tiers: list[SubscriptionTierItem]


class CreateSubscriptionRequest(BaseModel):
    tier: Literal["lite", "standard", "pro", "max"]


class CreateSubscriptionWechatResponse(BaseModel):
    order_no: str
    code_url: str
    amount: int  # CNY in 分
    expire_at: str


class SubscriptionOrderResponse(BaseModel):
    id: str
    tier: str
    tier_name: str
    quota: Decimal
    used_quota: Decimal
    remaining_quota: Decimal
    amount: int
    order_no: str
    status: str
    start_at: datetime
    expires_at: datetime
    paid_at: Optional[datetime] = None
    created_at: datetime


class SubscriptionStatusResponse(BaseModel):
    """当前订阅汇总信息"""

    has_active: bool
    total_quota: Decimal  # 所有活跃订阅的总额度
    total_used: Decimal  # 所有活跃订阅的已用额度
    total_remaining: Decimal  # 所有活跃订阅的剩余额度
    subscriptions: list[SubscriptionOrderResponse]
