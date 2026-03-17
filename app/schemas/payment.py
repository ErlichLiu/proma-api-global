from datetime import datetime
from decimal import Decimal
from typing import Literal, Optional

from pydantic import BaseModel


class CreatePaymentRequest(BaseModel):
    tier: Literal["trial", "basic", "standard", "premium"]


class CreateWechatPaymentResponse(BaseModel):
    order_no: str
    code_url: str
    amount: int
    expire_at: str


class CreateStripePaymentResponse(BaseModel):
    order_no: str
    checkout_url: str


class OrderStatusResponse(BaseModel):
    order_no: str
    status: str
    tier: str
    amount: int
    credits: Decimal
    payment_channel: str
    created_at: datetime
    paid_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None


class VerifyVipRequest(BaseModel):
    api_key: str


class VerifyVipResponse(BaseModel):
    success: bool
    discount_level: int
    message: str


class PaymentTierItem(BaseModel):
    id: str
    name: str
    credits: float
    amount_cny: int
    amount_usd: int
    original_cny: int
    original_usd: int
    has_discount: bool


class PaymentTiersResponse(BaseModel):
    tiers: list[PaymentTierItem]
    discount_level: int
    is_vip: bool
