from datetime import datetime, timedelta
from decimal import Decimal
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from app.configs.subscription import SUBSCRIPTION_DURATION_DAYS, SUBSCRIPTION_TIERS
from app.core.logger import logger
from app.models.enums import (
    PaymentChannel,
    SubscriptionOrderStatus,
    TransactionStatus,
    TransactionType,
)
from app.models.subscription_order import SubscriptionOrder
from app.models.transaction import CreditTransaction
from app.models.user import User
from app.utils.cuid import generate_cuid


async def create_subscription_order(
    db: AsyncSession,
    user: User,
    tier: str,
    payment_channel: PaymentChannel,
    order_no: str,
) -> SubscriptionOrder:
    """创建订阅订单（待支付状态）"""
    tier_config = SUBSCRIPTION_TIERS[tier]

    # 计算起始时间：如果有活跃订阅，从最晚到期时间开始；否则从现在开始
    start_at = datetime.utcnow()
    expires_at = start_at + timedelta(days=SUBSCRIPTION_DURATION_DAYS)

    order = SubscriptionOrder(
        id=generate_cuid(),
        userId=user.id,
        tier=tier,
        tierName=tier_config["name"],
        quota=tier_config["quota_usd"],
        usedQuota=Decimal("0.0000"),
        orderNo=order_no,
        amount=tier_config["amount_cny"],
        paymentChannel=payment_channel,
        status=SubscriptionOrderStatus.PENDING,
        startAt=start_at,
        expiresAt=expires_at,
    )

    db.add(order)
    await db.commit()
    await db.refresh(order)

    logger.info(
        f"[Subscription] Order created: {order_no} | user={user.id} | "
        f"tier={tier} | quota=${tier_config['quota_usd']} | expires={expires_at}"
    )
    return order


async def activate_subscription(
    db: AsyncSession,
    order: SubscriptionOrder,
    external_order_id: Optional[str] = None,
) -> bool:
    """支付成功后激活订阅

    Uses SELECT FOR UPDATE to prevent double-activation from concurrent webhook/polling.
    """
    # Re-fetch order with row lock
    result = await db.execute(
        select(SubscriptionOrder).where(SubscriptionOrder.id == order.id).with_for_update()
    )
    locked_order = result.scalar_one_or_none()
    if not locked_order:
        logger.error(f"[Subscription] Order not found for activation: {order.orderNo}")
        return False

    if locked_order.status == SubscriptionOrderStatus.ACTIVE:
        logger.warning(f"[Subscription] Order {locked_order.orderNo} already active (under lock)")
        return True

    # 获取用户
    result = await db.execute(select(User).where(User.id == locked_order.userId))
    user = result.scalar_one_or_none()
    if not user:
        logger.error(f"[Subscription] User not found for order {locked_order.orderNo}")
        return False

    now = datetime.utcnow()

    # 激活订阅
    locked_order.status = SubscriptionOrderStatus.ACTIVE
    locked_order.paidAt = now
    if external_order_id:
        locked_order.externalOrderId = external_order_id

    # 起始时间设为现在（支付成功时刻）
    locked_order.startAt = now
    locked_order.expiresAt = now + timedelta(days=SUBSCRIPTION_DURATION_DAYS)

    # 记录交易流水
    transaction = CreditTransaction(
        id=generate_cuid(),
        userId=user.id,
        type=TransactionType.SUBSCRIPTION,
        status=TransactionStatus.SUCCESS,
        paymentChannel=locked_order.paymentChannel,
        amount=locked_order.quota,
        balanceBefore=user.credits,
        balanceAfter=user.credits,  # 订阅不影响预充值余额
        externalOrderId=locked_order.orderNo,
        remark=f"订阅 {locked_order.tierName} ${locked_order.quota}/月",
    )
    db.add(transaction)

    await db.commit()

    # 激活订阅后失效缓存，确保 /v1/messages 等 SDK 端点能立即看到新订阅额度
    from app.core.auth_cache import invalidate_auth_cache_by_user, invalidate_subscription_cache

    invalidate_subscription_cache(user.id)
    invalidate_auth_cache_by_user(user.id)

    logger.info(
        f"[Subscription] Activated: {locked_order.orderNo} | user={user.id} | "
        f"tier={locked_order.tier} | quota=${locked_order.quota} | "
        f"expires={locked_order.expiresAt}"
    )
    return True


async def get_subscription_order_by_no(
    db: AsyncSession, order_no: str
) -> Optional[SubscriptionOrder]:
    """根据订单号获取订阅订单"""
    result = await db.execute(
        select(SubscriptionOrder).where(SubscriptionOrder.orderNo == order_no)
    )
    return result.scalar_one_or_none()


async def get_active_subscriptions_async(db: AsyncSession, user_id: str) -> list[SubscriptionOrder]:
    """获取用户所有活跃订阅（按创建时间正序，用于 FIFO 消耗）"""
    now = datetime.utcnow()
    result = await db.execute(
        select(SubscriptionOrder)
        .where(
            SubscriptionOrder.userId == user_id,
            SubscriptionOrder.status == SubscriptionOrderStatus.ACTIVE,
        )
        .order_by(SubscriptionOrder.createdAt.asc())
    )
    subscriptions = list(result.scalars().all())

    # 懒过期检查
    active = []
    for sub in subscriptions:
        if sub.expiresAt <= now:
            sub.status = SubscriptionOrderStatus.EXPIRED
            logger.info(f"[Subscription] Expired: {sub.orderNo} | user={user_id}")
        else:
            active.append(sub)

    if len(active) != len(subscriptions):
        await db.commit()

    return active


def get_active_subscriptions(db: Session, user_id: str) -> list[SubscriptionOrder]:
    """获取用户所有活跃订阅（同步版本，用于 usage 扣费）"""
    now = datetime.utcnow()
    subscriptions = (
        db.query(SubscriptionOrder)
        .filter(
            SubscriptionOrder.userId == user_id,
            SubscriptionOrder.status == SubscriptionOrderStatus.ACTIVE,
        )
        .order_by(SubscriptionOrder.createdAt.asc())
        .all()
    )

    # 懒过期检查
    active = []
    expired_count = 0
    for sub in subscriptions:
        if sub.expiresAt <= now:
            sub.status = SubscriptionOrderStatus.EXPIRED
            expired_count += 1
            logger.info(f"[Subscription] Expired: {sub.orderNo} | user={user_id}")
        else:
            active.append(sub)

    if expired_count > 0:
        db.commit()

    return active


def deduct_from_subscriptions(db: Session, user_id: str, cost: Decimal) -> Decimal:
    """
    从用户订阅额度中 FIFO 扣除费用。
    返回值：未能从订阅中扣除的剩余费用（需要从 credits 中扣除）。
    如果返回 0，表示完全由订阅覆盖。
    """
    if cost <= Decimal("0"):
        return Decimal("0")

    active_subs = get_active_subscriptions(db, user_id)
    if not active_subs:
        logger.debug(
            f"[Subscription] No active subscriptions for user={user_id}, fallback to credits"
        )
        return cost

    remaining = cost
    for sub in active_subs:
        available = sub.quota - sub.usedQuota
        if available <= Decimal("0"):
            continue

        deduct = min(available, remaining)
        sub.usedQuota += deduct
        remaining -= deduct

        logger.info(
            f"[Subscription] Deducted ${deduct} from {sub.orderNo} | "
            f"user={user_id} | remaining_quota=${sub.quota - sub.usedQuota}"
        )

        if remaining <= Decimal("0"):
            break

    return remaining


async def async_deduct_from_subscriptions(db: AsyncSession, user_id: str, cost: Decimal) -> Decimal:
    """
    异步版本：从用户订阅额度中 FIFO 扣除费用。
    用于 speech 等使用 AsyncSession 的端点。
    """
    if cost <= Decimal("0"):
        return Decimal("0")

    active_subs = await get_active_subscriptions_async(db, user_id)
    if not active_subs:
        logger.debug(
            f"[Subscription] No active subscriptions for user={user_id}, fallback to credits"
        )
        return cost

    remaining = cost
    for sub in active_subs:
        available = sub.quota - sub.usedQuota
        if available <= Decimal("0"):
            continue

        deduct = min(available, remaining)
        sub.usedQuota += deduct
        remaining -= deduct

        logger.info(
            f"[Subscription] Deducted ${deduct} from {sub.orderNo} | "
            f"user={user_id} | remaining_quota=${sub.quota - sub.usedQuota}"
        )

        if remaining <= Decimal("0"):
            break

    return remaining


def get_subscription_remaining(db: Session, user_id: str) -> Decimal:
    """获取用户所有活跃订阅的剩余额度总和"""
    active_subs = get_active_subscriptions(db, user_id)
    total = Decimal("0")
    for sub in active_subs:
        remaining = sub.quota - sub.usedQuota
        if remaining > Decimal("0"):
            total += remaining
    return total


async def get_user_subscription_orders(
    db: AsyncSession, user_id: str, limit: int = 20
) -> list[SubscriptionOrder]:
    """获取用户的订阅历史"""
    result = await db.execute(
        select(SubscriptionOrder)
        .where(SubscriptionOrder.userId == user_id)
        .order_by(SubscriptionOrder.createdAt.desc())
        .limit(limit)
    )
    return list(result.scalars().all())


async def mark_subscription_expired(db: AsyncSession, order: SubscriptionOrder) -> None:
    """标记订阅过期"""
    order.status = SubscriptionOrderStatus.EXPIRED
    await db.commit()
    logger.info(f"[Subscription] Marked expired: {order.orderNo}")


async def mark_subscription_cancelled(db: AsyncSession, order: SubscriptionOrder) -> None:
    """标记订阅取消（支付失败等）"""
    order.status = SubscriptionOrderStatus.CANCELLED
    await db.commit()
    logger.info(f"[Subscription] Cancelled: {order.orderNo}")
