from decimal import Decimal
from typing import TypedDict


class SubscriptionTierConfig(TypedDict):
    quota_usd: Decimal
    amount_cny: int  # in 分 (cents)
    name: str


# 订阅档位配置
SUBSCRIPTION_TIERS: dict[str, SubscriptionTierConfig] = {
    "lite": {
        "quota_usd": Decimal("20.00"),
        "amount_cny": 10000,  # ¥100
        "name": "Lite",
    },
    "standard": {
        "quota_usd": Decimal("50.00"),
        "amount_cny": 20000,  # ¥200
        "name": "Standard",
    },
    "pro": {
        "quota_usd": Decimal("150.00"),
        "amount_cny": 50000,  # ¥500
        "name": "Pro",
    },
    "max": {
        "quota_usd": Decimal("350.00"),
        "amount_cny": 100000,  # ¥1000
        "name": "Max",
    },
}

# 订阅有效期（天）
SUBSCRIPTION_DURATION_DAYS = 31

# 订阅支付过期时间（分钟）
SUBSCRIPTION_PAYMENT_EXPIRE_MINUTES = 5
