from datetime import datetime, timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.configs.subscription import SUBSCRIPTION_DURATION_DAYS, SUBSCRIPTION_TIERS
from app.core.logger import logger
from app.database import get_async_db
from app.dependencies import get_admin_user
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

router = APIRouter()


class GiftSubscriptionRequest(BaseModel):
    tier: str  # lite/standard/pro/max


class GiftSubscriptionResponse(BaseModel):
    order_no: str
    tier: str
    tier_name: str
    quota: float
    start_at: str
    expires_at: str


@router.post("/{user_id}/gift-subscription", response_model=GiftSubscriptionResponse)
async def gift_subscription(
    user_id: str,
    request: GiftSubscriptionRequest,
    admin_user: User = Depends(get_admin_user),
    db: AsyncSession = Depends(get_async_db),
):
    """管理员赠送订阅给用户"""
    tier = request.tier
    if tier not in SUBSCRIPTION_TIERS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid tier: {tier}. Must be one of: {list(SUBSCRIPTION_TIERS.keys())}",
        )

    # 检查目标用户是否存在
    result = await db.execute(select(User).where(User.id == user_id))
    target_user = result.scalar_one_or_none()
    if not target_user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    tier_config = SUBSCRIPTION_TIERS[tier]
    now = datetime.utcnow()
    expires_at = now + timedelta(days=SUBSCRIPTION_DURATION_DAYS)

    # 生成订单号
    order_no = f"GIFT-{generate_cuid()}"

    # 创建已激活的订阅订单
    order = SubscriptionOrder(
        id=generate_cuid(),
        userId=user_id,
        tier=tier,
        tierName=tier_config["name"],
        quota=tier_config["quota_usd"],
        usedQuota=Decimal("0.0000"),
        orderNo=order_no,
        amount=0,  # 赠送订单金额为 0
        paymentChannel=PaymentChannel.MANUAL,
        status=SubscriptionOrderStatus.ACTIVE,
        startAt=now,
        expiresAt=expires_at,
        paidAt=now,
    )
    db.add(order)

    # 记录交易流水
    transaction = CreditTransaction(
        id=generate_cuid(),
        userId=user_id,
        type=TransactionType.SUBSCRIPTION,
        status=TransactionStatus.SUCCESS,
        paymentChannel=PaymentChannel.MANUAL,
        amount=tier_config["quota_usd"],
        balanceBefore=target_user.credits,
        balanceAfter=target_user.credits,
        externalOrderId=order_no,
        remark=f"管理员赠送 {tier_config['name']} 订阅 (by {admin_user.email})",
    )
    db.add(transaction)

    await db.commit()

    # 赠送订阅后失效缓存，确保 SDK 端点能立即看到新订阅额度
    from app.core.auth_cache import invalidate_auth_cache_by_user, invalidate_subscription_cache

    invalidate_subscription_cache(user_id)
    invalidate_auth_cache_by_user(user_id)

    logger.info(
        f"[Admin] Subscription gifted: admin={admin_user.email}, "
        f"target={target_user.email} ({user_id}), tier={tier}, "
        f"quota=${tier_config['quota_usd']}, expires={expires_at}"
    )

    return GiftSubscriptionResponse(
        order_no=order_no,
        tier=tier,
        tier_name=tier_config["name"],
        quota=float(tier_config["quota_usd"]),
        start_at=now.isoformat() + "Z",
        expires_at=expires_at.isoformat() + "Z",
    )
