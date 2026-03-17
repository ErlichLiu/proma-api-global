from datetime import datetime
from decimal import Decimal

from sqlalchemy import case, update
from sqlalchemy.orm import Session

from app.core.auth_cache import invalidate_auth_cache_by_user, invalidate_subscription_cache
from app.core.logger import logger
from app.models.enums import BillingMode
from app.models.model import Model
from app.models.usage import UsageLog
from app.models.user import User
from app.services.subscription import deduct_from_subscriptions, get_subscription_remaining

# 最低余额阈值 - 低于此值时提示用户充值
MINIMUM_BALANCE_THRESHOLD = Decimal("0.5")


def calculate_cost(
    prompt_tokens: int,
    completion_tokens: int,
    input_price_per_1m: Decimal,
    output_price_per_1m: Decimal,
) -> Decimal:
    """Calculate cost based on token usage and pricing"""
    input_cost = (Decimal(prompt_tokens) * input_price_per_1m) / Decimal(1_000_000)
    output_cost = (Decimal(completion_tokens) * output_price_per_1m) / Decimal(1_000_000)
    return input_cost + output_cost


def record_usage(
    db: Session,
    user: User,
    model: Model,
    prompt_tokens: int,
    completion_tokens: int,
    conversation_id: str = None,
    is_api_key_request: bool = False,
) -> UsageLog:
    """
    Record usage and deduct from user's balance/quota.

    对于 Electron 应用请求 (is_api_key_request=False):
      优先从订阅额度中 FIFO 扣除，不够的部分从 credits 扣除。
    对于 API Key 请求 (is_api_key_request=True):
      只从 credits 扣除，不使用订阅额度。
    """
    # Calculate cost
    cost = calculate_cost(
        prompt_tokens, completion_tokens, model.inputPricePer1M, model.outputPricePer1M
    )

    # Create usage log
    usage_log = UsageLog(
        userId=user.id,
        modelId=model.id,
        conversationId=conversation_id,
        inputTokens=prompt_tokens,
        outputTokens=completion_tokens,
        totalCost=cost,
    )
    db.add(usage_log)

    # Update cumulative usage with atomic SQL
    db.execute(update(User).where(User.id == user.id).values(usedQuota=User.usedQuota + cost))

    if is_api_key_request:
        # API Key 请求：只扣 credits，使用原子 SQL 防止并发覆盖
        db.execute(
            update(User)
            .where(User.id == user.id)
            .values(
                credits=case(
                    (User.credits >= cost, User.credits - cost),
                    else_=Decimal("0"),
                )
            )
        )
        # 失效认证缓存，保持 SDK 端点 credits 同步
        invalidate_auth_cache_by_user(user.id)
    else:
        # Electron 应用请求：先扣订阅，再扣 credits
        remaining_cost = deduct_from_subscriptions(db, user.id, cost)
        if remaining_cost > Decimal("0"):
            # 订阅额度不够，从 credits 中补扣，使用原子 SQL
            db.execute(
                update(User)
                .where(User.id == user.id)
                .values(
                    credits=case(
                        (User.credits >= remaining_cost, User.credits - remaining_cost),
                        else_=Decimal("0"),
                    )
                )
            )
            # credits 变动，失效认证缓存
            invalidate_auth_cache_by_user(user.id)
        # 订阅扣费后失效订阅缓存，保持 SDK 端点订阅额度同步
        invalidate_subscription_cache(user.id)

    db.commit()
    db.refresh(usage_log)

    logger.debug(
        f"Usage recorded | user_id={user.id} | model={model.id} | "
        f"tokens={prompt_tokens}+{completion_tokens} | cost={cost} | "
        f"api_key={is_api_key_request}"
    )
    return usage_log


def check_quota(user: User, db: Session = None, is_api_key_request: bool = False) -> bool:
    """
    Check if user has sufficient quota.

    对于 API Key 请求：只检查 credits。
    对于 Electron 应用请求：检查订阅额度 + credits。
    """
    if is_api_key_request:
        # API Key 只能用 credits
        return user.credits > Decimal("0")

    # Electron 应用：先检查订阅额度
    if db:
        sub_remaining = get_subscription_remaining(db, user.id)
        if sub_remaining > Decimal("0"):
            return True

    # 再检查 credits
    return user.credits > Decimal("0")


def check_balance_sufficient(
    user: User, db: Session = None, is_api_key_request: bool = False
) -> tuple[bool, str]:
    """
    Check if user has sufficient balance above the minimum threshold.
    Returns (is_sufficient, message).

    This is a pre-check before starting expensive operations like Flow Agent.
    It warns users when balance is low (< 0.5) so they can recharge before running out.
    """
    if is_api_key_request:
        # API Key 只看 credits
        if user.credits < MINIMUM_BALANCE_THRESHOLD:
            return (
                False,
                f"余额不足，当前余额 ${user.credits:.2f}，请充值后继续使用",
            )
        return (True, "")

    # Electron 应用：订阅额度 + credits
    total_available = user.credits
    if db:
        total_available += get_subscription_remaining(db, user.id)

    if total_available < MINIMUM_BALANCE_THRESHOLD:
        return (
            False,
            f"额度不足，当前可用 ${total_available:.2f}，请充值或购买订阅",
        )
    return (True, "")


def reset_monthly_quota_if_needed(db: Session, user: User):
    """Reset monthly quota if reset date has passed"""
    if user.billingMode != BillingMode.SUBSCRIPTION:
        return

    if user.quotaResetAt and datetime.utcnow() >= user.quotaResetAt:
        user.usedQuotaMonthly = Decimal("0")
        # Set next reset date to 1st of next month
        now = datetime.utcnow()
        if now.month == 12:
            next_reset = datetime(now.year + 1, 1, 1)
        else:
            next_reset = datetime(now.year, now.month + 1, 1)
        user.quotaResetAt = next_reset
        db.commit()
        logger.info(f"Monthly quota reset | user_id={user.id} | next_reset={next_reset}")
