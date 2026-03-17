from datetime import datetime, timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.configs.subscription import SUBSCRIPTION_PAYMENT_EXPIRE_MINUTES, SUBSCRIPTION_TIERS
from app.core.logger import logger
from app.database import get_async_db
from app.dependencies import get_current_active_user
from app.models.enums import PaymentChannel, SubscriptionOrderStatus
from app.models.user import User
from app.schemas.subscription import (
    CreateSubscriptionRequest,
    CreateSubscriptionWechatResponse,
    SubscriptionOrderResponse,
    SubscriptionStatusResponse,
    SubscriptionTierItem,
    SubscriptionTiersResponse,
)
from app.services import subscription as subscription_service
from app.services import wechat_pay

router = APIRouter()


def _build_order_response(order) -> SubscriptionOrderResponse:
    """构建订阅订单响应"""
    remaining = max(Decimal("0"), order.quota - order.usedQuota)
    return SubscriptionOrderResponse(
        id=order.id,
        tier=order.tier,
        tier_name=order.tierName,
        quota=order.quota,
        used_quota=order.usedQuota,
        remaining_quota=remaining,
        amount=order.amount,
        order_no=order.orderNo,
        status=order.status.value,
        start_at=order.startAt,
        expires_at=order.expiresAt,
        paid_at=order.paidAt,
        created_at=order.createdAt,
    )


@router.get("/tiers", response_model=SubscriptionTiersResponse)
async def get_subscription_tiers(
    current_user: User = Depends(get_current_active_user),
):
    """获取订阅档位列表"""
    tiers = []
    for tier_id, config in SUBSCRIPTION_TIERS.items():
        tiers.append(
            SubscriptionTierItem(
                id=tier_id,
                name=config["name"],
                quota_usd=float(config["quota_usd"]),
                amount_cny=config["amount_cny"],
            )
        )
    return SubscriptionTiersResponse(tiers=tiers)


@router.get("/current", response_model=SubscriptionStatusResponse)
async def get_current_subscription(
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_async_db),
):
    """获取用户当前活跃订阅汇总"""
    active_subs = await subscription_service.get_active_subscriptions_async(db, current_user.id)

    total_quota = Decimal("0")
    total_used = Decimal("0")
    items = []
    for sub in active_subs:
        total_quota += sub.quota
        total_used += sub.usedQuota
        items.append(_build_order_response(sub))

    return SubscriptionStatusResponse(
        has_active=len(items) > 0,
        total_quota=total_quota,
        total_used=total_used,
        total_remaining=max(Decimal("0"), total_quota - total_used),
        subscriptions=items,
    )


@router.post("/wechat/create", response_model=CreateSubscriptionWechatResponse)
async def create_subscription_wechat(
    request: CreateSubscriptionRequest,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_async_db),
):
    """创建订阅微信支付订单"""
    if request.tier not in SUBSCRIPTION_TIERS:
        raise HTTPException(status_code=400, detail="Invalid subscription tier")

    tier_config = SUBSCRIPTION_TIERS[request.tier]

    # 生成订单号
    order_no = wechat_pay.generate_order_no()

    # 创建订阅订单
    order = await subscription_service.create_subscription_order(
        db, current_user, request.tier, PaymentChannel.WECHAT, order_no
    )

    # 调用微信支付
    notify_url = f"{settings.API_BASE_URL}/api/v1/subscription/wechat/notify"
    result = await wechat_pay.create_native_payment(
        description=f"Proma {tier_config['name']} 订阅",
        order_no=order_no,
        amount=tier_config["amount_cny"],
        notify_url=notify_url,
    )

    if not result or "code_url" not in result:
        await subscription_service.mark_subscription_cancelled(db, order)
        raise HTTPException(status_code=500, detail="Failed to create WeChat payment")

    expire_at = datetime.utcnow() + timedelta(minutes=SUBSCRIPTION_PAYMENT_EXPIRE_MINUTES)

    return CreateSubscriptionWechatResponse(
        order_no=order_no,
        code_url=result["code_url"],
        amount=tier_config["amount_cny"],
        expire_at=expire_at.isoformat() + "Z",
    )


@router.post("/wechat/notify")
async def subscription_wechat_notify(
    request: Request,
    db: AsyncSession = Depends(get_async_db),
):
    """微信支付订阅回调"""
    try:
        body = await request.json()
        logger.info(f"[Subscription] WeChat notify received: {body.get('event_type')}")

        if body.get("event_type") != "TRANSACTION.SUCCESS":
            return {"code": "SUCCESS", "message": "OK"}

        resource = body.get("resource", {})
        config = wechat_pay.get_wechat_config()
        if not config:
            logger.error("[Subscription] WeChat config missing")
            return {"code": "FAIL", "message": "Config error"}

        # 解密通知内容
        decrypted = wechat_pay.decrypt_notification(
            ciphertext=resource.get("ciphertext", ""),
            associated_data=resource.get("associated_data", ""),
            nonce=resource.get("nonce", ""),
            apiv3_key=config.apiv3_key,
        )

        if not decrypted:
            logger.error("[Subscription] Failed to decrypt WeChat notification")
            return {"code": "FAIL", "message": "Decrypt error"}

        order_no = decrypted.get("out_trade_no")
        transaction_id = decrypted.get("transaction_id")
        trade_state = decrypted.get("trade_state")

        logger.info(f"[Subscription] WeChat payment: order={order_no}, state={trade_state}")

        if trade_state != "SUCCESS":
            return {"code": "SUCCESS", "message": "OK"}

        # 查找并激活订阅
        order = await subscription_service.get_subscription_order_by_no(db, order_no)
        if not order:
            logger.warning(f"[Subscription] Order not found: {order_no}")
            return {"code": "SUCCESS", "message": "OK"}

        await subscription_service.activate_subscription(db, order, transaction_id)

        return {"code": "SUCCESS", "message": "OK"}

    except Exception as e:
        logger.error(f"[Subscription] WeChat notify error: {e}")
        return {"code": "FAIL", "message": str(e)}


@router.get("/orders/{order_no}", response_model=SubscriptionOrderResponse)
async def get_subscription_order_status(
    order_no: str,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_async_db),
):
    """查询订阅订单状态（支持微信轮询）"""
    order = await subscription_service.get_subscription_order_by_no(db, order_no)

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    if order.userId != current_user.id:
        raise HTTPException(status_code=403, detail="Access denied")

    # 对 PENDING 状态的微信订单，主动查询微信 API
    if (
        order.status == SubscriptionOrderStatus.PENDING
        and order.paymentChannel == PaymentChannel.WECHAT
    ):
        wechat_result = await wechat_pay.query_order(order_no)
        if wechat_result and wechat_result.get("trade_state") == "SUCCESS":
            transaction_id = wechat_result.get("transaction_id")
            await subscription_service.activate_subscription(db, order, transaction_id)
            # 刷新订单
            order = await subscription_service.get_subscription_order_by_no(db, order_no)
            logger.info(f"[Subscription] Order {order_no} activated via polling")

    return _build_order_response(order)


@router.get("/history", response_model=list[SubscriptionOrderResponse])
async def get_subscription_history(
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_async_db),
):
    """获取订阅历史"""
    orders = await subscription_service.get_user_subscription_orders(db, current_user.id)
    return [_build_order_response(order) for order in orders]
