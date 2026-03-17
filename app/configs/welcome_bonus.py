"""新手奖励配置模块

定义新用户首次登录奖励的金额、文案等配置信息。
"""

from decimal import Decimal

from pydantic import BaseModel


class WelcomeBonusConfig(BaseModel):
    """新手奖励配置"""

    enabled: bool = True
    amount: Decimal = Decimal("1.0000")  # 1 USD
    currency: str = "USD"

    # 多语言文案 - 简短版本
    messages: dict[str, str] = {
        "zh": "完成首次登录即送 $1 体验金，永久有效",
        "en": "Get $1 credit on first login",
    }

    # 多语言说明 - 详细版本
    descriptions: dict[str, str] = {
        "zh": "注册成功后,首次登录即可获得 $1 美金体验金,永久有效,无需充值即可体验 Flow Agents 功能!",
        "en": "Complete your first login after registration to receive $1 USD credit. No expiration, start chatting with AI for free!",
    }


# 单例配置
WELCOME_BONUS_CONFIG = WelcomeBonusConfig()
