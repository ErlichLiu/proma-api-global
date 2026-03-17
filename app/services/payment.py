from datetime import datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.configs.payment import DISCOUNT_LEVELS, RECHARGE_TIERS
from app.core.logger import logger
from app.models.enums import PaymentChannel, PaymentStatus, TransactionStatus, TransactionType
from app.models.payment_order import PaymentOrder
from app.models.transaction import CreditTransaction
from app.models.user import User
from app.utils.cuid import generate_cuid


def calculate_payment_amount(
    tier: str, payment_channel: PaymentChannel, discount_level: int = 0
) -> tuple[int, Decimal]:
    """
    Calculate payment amount based on tier, channel, and discount.
    Returns: (amount_in_cents, credits)
    """
    tier_config = RECHARGE_TIERS.get(tier)
    if not tier_config:
        raise ValueError(f"Invalid tier: {tier}")

    if payment_channel == PaymentChannel.WECHAT:
        base_amount = tier_config["amount_cny"]
    else:
        base_amount = tier_config["amount_usd"]

    discount_rate = DISCOUNT_LEVELS.get(discount_level, Decimal("1.00"))
    final_amount = int(Decimal(str(base_amount)) * discount_rate)

    return final_amount, tier_config["credits"]


async def create_payment_order(
    db: AsyncSession, user: User, tier: str, payment_channel: PaymentChannel, order_no: str
) -> PaymentOrder:
    """Create a new payment order."""
    amount, credits = calculate_payment_amount(tier, payment_channel, user.discountLevel)

    order = PaymentOrder(
        id=generate_cuid(),
        userId=user.id,
        orderNo=order_no,
        amount=amount,
        credits=credits,
        tier=tier,
        paymentChannel=payment_channel,
        status=PaymentStatus.PENDING,
    )

    db.add(order)
    await db.commit()
    await db.refresh(order)

    logger.info(f"Payment order created: {order_no} for user {user.id}")
    return order


async def get_order_by_no(db: AsyncSession, order_no: str) -> Optional[PaymentOrder]:
    """Get payment order by order number."""
    result = await db.execute(select(PaymentOrder).where(PaymentOrder.orderNo == order_no))
    return result.scalar_one_or_none()


async def complete_payment(
    db: AsyncSession, order: PaymentOrder, external_order_id: Optional[str] = None
) -> bool:
    """
    Complete payment: update order status, create transaction, add credits.

    Uses SELECT FOR UPDATE + atomic status transition to prevent double-completion
    when concurrent webhook/polling requests arrive simultaneously.
    """
    # Re-fetch order with row lock to prevent concurrent completion
    result = await db.execute(
        select(PaymentOrder).where(PaymentOrder.id == order.id).with_for_update()
    )
    locked_order = result.scalar_one_or_none()
    if not locked_order:
        logger.error(f"Order not found for completion: {order.orderNo}")
        return False

    # Idempotency check under row lock - safe from race conditions
    if locked_order.status == PaymentStatus.COMPLETED:
        logger.warning(f"Order {locked_order.orderNo} already completed (under lock)")
        return True

    # Get user with row lock to prevent concurrent balance modifications
    result = await db.execute(select(User).where(User.id == locked_order.userId).with_for_update())
    user = result.scalar_one_or_none()
    if not user:
        logger.error(f"User not found for order {locked_order.orderNo}")
        return False

    # Update order status
    locked_order.status = PaymentStatus.COMPLETED
    locked_order.paidAt = datetime.utcnow()
    locked_order.completedAt = datetime.utcnow()
    if external_order_id:
        locked_order.externalOrderId = external_order_id

    # Record balance snapshot before atomic update
    balance_before = user.credits

    # Atomic SQL update for credits to prevent lost updates
    await db.execute(
        update(User).where(User.id == user.id).values(credits=User.credits + locked_order.credits)
    )

    # Create credit transaction
    transaction = CreditTransaction(
        id=generate_cuid(),
        userId=user.id,
        type=TransactionType.RECHARGE,
        status=TransactionStatus.SUCCESS,
        paymentChannel=locked_order.paymentChannel,
        amount=locked_order.credits,
        balanceBefore=balance_before,
        balanceAfter=balance_before + locked_order.credits,
        externalOrderId=locked_order.orderNo,
        remark=f"充值 {RECHARGE_TIERS[locked_order.tier]['name']} ${locked_order.credits}",
    )
    db.add(transaction)

    await db.commit()

    # 充值成功后失效认证缓存，确保下次请求（尤其是 SDK 兼容端点）使用最新 credits
    from app.core.auth_cache import invalidate_auth_cache_by_user, invalidate_subscription_cache

    invalidate_auth_cache_by_user(user.id)
    invalidate_subscription_cache(user.id)

    logger.info(
        f"Payment completed: {locked_order.orderNo}, "
        f"credits: {locked_order.credits}, user: {user.id}"
    )

    return True


async def mark_order_failed(
    db: AsyncSession, order: PaymentOrder, reason: Optional[str] = None
) -> None:
    """Mark order as failed."""
    order.status = PaymentStatus.FAILED
    if reason:
        logger.warning(f"Order {order.orderNo} failed: {reason}")
    await db.commit()


async def mark_order_expired(db: AsyncSession, order: PaymentOrder) -> None:
    """Mark order as expired."""
    order.status = PaymentStatus.EXPIRED
    await db.commit()
    logger.info(f"Order {order.orderNo} expired")


async def get_user_orders(db: AsyncSession, user_id: str, limit: int = 20) -> list[PaymentOrder]:
    """Get user's payment orders."""
    result = await db.execute(
        select(PaymentOrder)
        .where(PaymentOrder.userId == user_id)
        .order_by(PaymentOrder.createdAt.desc())
        .limit(limit)
    )
    return list(result.scalars().all())
