from decimal import Decimal
from typing import TypedDict


class TierConfig(TypedDict):
    credits: Decimal
    amount_cny: int  # in cents (分)
    amount_usd: int  # in cents
    name: str


RECHARGE_TIERS: dict[str, TierConfig] = {
    "trial": {
        "credits": Decimal("5.00"),
        "amount_cny": 3500,
        "amount_usd": 500,
        "name": "体验版",
    },
    "basic": {
        "credits": Decimal("10.00"),
        "amount_cny": 7000,
        "amount_usd": 1000,
        "name": "基础版",
    },
    "standard": {
        "credits": Decimal("20.00"),
        "amount_cny": 14000,
        "amount_usd": 2000,
        "name": "标准版",
    },
    "premium": {
        "credits": Decimal("40.00"),
        "amount_cny": 28000,
        "amount_usd": 4000,
        "name": "高级版",
    },
}

DISCOUNT_LEVELS: dict[int, Decimal] = {
    0: Decimal("1.00"),
    1: Decimal("0.90"),
}

# VIP threshold: used quota >= $120
VIP_THRESHOLD_USD = Decimal("120")

# Payment expiration time in minutes
PAYMENT_EXPIRE_MINUTES = 5
