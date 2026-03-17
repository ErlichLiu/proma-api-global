from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.configs.payment import DISCOUNT_LEVELS, PAYMENT_EXPIRE_MINUTES, RECHARGE_TIERS
from app.core.logger import logger
from app.database import get_async_db
from app.dependencies import get_current_active_user
from app.models.enums import PaymentChannel
from app.models.user import User
from app.schemas.payment import (
    CreatePaymentRequest,
    CreateStripePaymentResponse,
    CreateWechatPaymentResponse,
    OrderStatusResponse,
    PaymentTierItem,
    PaymentTiersResponse,
    VerifyVipRequest,
    VerifyVipResponse,
)
from app.services import payment as payment_service
from app.services import stripe_pay, wechat_pay
from app.services import vip as vip_service

router = APIRouter()


@router.get("/tiers", response_model=PaymentTiersResponse)
async def get_payment_tiers(
    current_user: User = Depends(get_current_active_user),
):
    """Get available payment tiers with user's discount applied."""
    tiers = []
    discount_rate = DISCOUNT_LEVELS.get(current_user.discountLevel, 1.0)

    for tier_id, config in RECHARGE_TIERS.items():
        discounted_cny = int(config["amount_cny"] * float(discount_rate))
        discounted_usd = int(config["amount_usd"] * float(discount_rate))

        tiers.append(
            PaymentTierItem(
                id=tier_id,
                name=config["name"],
                credits=float(config["credits"]),
                amount_cny=discounted_cny,
                amount_usd=discounted_usd,
                original_cny=config["amount_cny"],
                original_usd=config["amount_usd"],
                has_discount=current_user.discountLevel > 0,
            )
        )

    return PaymentTiersResponse(
        tiers=tiers,
        discount_level=current_user.discountLevel,
        is_vip=current_user.discountLevel > 0,
    )


@router.post("/verify-vip", response_model=VerifyVipResponse)
async def verify_vip(
    request: VerifyVipRequest,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_async_db),
):
    """Verify DeepClaude API key and apply VIP discount."""
    success, message = await vip_service.apply_vip_discount(current_user, request.api_key, db)

    # Return discount_level=1 if verification succeeded, otherwise keep original
    discount_level = 1 if success else current_user.discountLevel

    return VerifyVipResponse(
        success=success,
        discount_level=discount_level,
        message=message,
    )


@router.post("/wechat/create", response_model=CreateWechatPaymentResponse)
async def create_wechat_payment(
    request: CreatePaymentRequest,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_async_db),
):
    """Create WeChat Native Pay order."""
    if request.tier not in RECHARGE_TIERS:
        raise HTTPException(status_code=400, detail="Invalid tier")

    # Generate order number
    order_no = wechat_pay.generate_order_no()

    # Create payment order in DB
    order = await payment_service.create_payment_order(
        db, current_user, request.tier, PaymentChannel.WECHAT, order_no
    )

    # Create WeChat payment
    tier_config = RECHARGE_TIERS[request.tier]
    notify_url = f"{settings.API_BASE_URL}/api/v1/payment/wechat/notify"

    result = await wechat_pay.create_native_payment(
        description=f"Proma {tier_config['name']}",
        order_no=order_no,
        amount=order.amount,
        notify_url=notify_url,
    )

    if not result or "code_url" not in result:
        await payment_service.mark_order_failed(db, order, "WeChat API failed")
        raise HTTPException(status_code=500, detail="Failed to create WeChat payment")

    expire_at = datetime.utcnow() + timedelta(minutes=PAYMENT_EXPIRE_MINUTES)

    return CreateWechatPaymentResponse(
        order_no=order_no,
        code_url=result["code_url"],
        amount=order.amount,
        expire_at=expire_at.isoformat() + "Z",  # Add Z suffix to indicate UTC
    )


@router.post("/wechat/notify")
async def wechat_notify(
    request: Request,
    db: AsyncSession = Depends(get_async_db),
):
    """WeChat Pay notification webhook."""
    try:
        body = await request.json()
        logger.info(f"WeChat notify received: {body.get('event_type')}")

        if body.get("event_type") != "TRANSACTION.SUCCESS":
            return {"code": "SUCCESS", "message": "OK"}

        resource = body.get("resource", {})
        config = wechat_pay.get_wechat_config()
        if not config:
            logger.error("WeChat config missing")
            return {"code": "FAIL", "message": "Config error"}

        # Decrypt resource
        decrypted = wechat_pay.decrypt_notification(
            ciphertext=resource.get("ciphertext", ""),
            associated_data=resource.get("associated_data", ""),
            nonce=resource.get("nonce", ""),
            apiv3_key=config.apiv3_key,
        )

        if not decrypted:
            logger.error("Failed to decrypt WeChat notification")
            return {"code": "FAIL", "message": "Decrypt error"}

        order_no = decrypted.get("out_trade_no")
        transaction_id = decrypted.get("transaction_id")
        trade_state = decrypted.get("trade_state")

        logger.info(f"WeChat payment: order={order_no}, state={trade_state}")

        if trade_state != "SUCCESS":
            return {"code": "SUCCESS", "message": "OK"}

        # Find and complete order
        order = await payment_service.get_order_by_no(db, order_no)
        if not order:
            logger.warning(f"Order not found: {order_no}")
            return {"code": "SUCCESS", "message": "OK"}

        await payment_service.complete_payment(db, order, transaction_id)

        return {"code": "SUCCESS", "message": "OK"}

    except Exception as e:
        logger.error(f"WeChat notify error: {e}")
        return {"code": "FAIL", "message": str(e)}


@router.post("/stripe/create", response_model=CreateStripePaymentResponse)
async def create_stripe_payment(
    request: CreatePaymentRequest,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_async_db),
):
    """Create Stripe Checkout Session."""
    if request.tier not in RECHARGE_TIERS:
        raise HTTPException(status_code=400, detail="Invalid tier")

    # Generate order number
    order_no = wechat_pay.generate_order_no()  # Reuse order number generator

    # Create payment order in DB
    order = await payment_service.create_payment_order(
        db, current_user, request.tier, PaymentChannel.STRIPE, order_no
    )

    # Create Stripe session
    success_url = f"{settings.WEB_BASE_URL}/billing?order_no={order_no}&status=success"
    cancel_url = f"{settings.WEB_BASE_URL}/billing?status=cancelled"

    # Check if user is VIP for coupon discount
    is_vip = current_user.discountLevel > 0

    checkout_url = await stripe_pay.create_checkout_session(
        order_no=order_no,
        tier=request.tier,
        user_email=current_user.email,
        success_url=success_url,
        cancel_url=cancel_url,
        is_vip=is_vip,
    )

    if not checkout_url:
        await payment_service.mark_order_failed(db, order, "Stripe API failed")
        raise HTTPException(status_code=500, detail="Failed to create Stripe session")

    return CreateStripePaymentResponse(
        order_no=order_no,
        checkout_url=checkout_url,
    )


@router.post("/stripe/webhook")
async def stripe_webhook(
    request: Request,
    db: AsyncSession = Depends(get_async_db),
):
    """Stripe webhook handler."""
    payload = await request.body()
    sig_header = request.headers.get("stripe-signature", "")

    event = stripe_pay.verify_webhook_signature(payload, sig_header)
    if not event:
        raise HTTPException(status_code=400, detail="Invalid signature")

    logger.info(f"Stripe webhook: {event['type']}")

    if event["type"] == "checkout.session.completed":
        session = event["data"]["object"]
        order_no = session.get("metadata", {}).get("order_no")
        session_id = session.get("id")

        if order_no:
            order = await payment_service.get_order_by_no(db, order_no)
            if order:
                await payment_service.complete_payment(db, order, session_id)

    return {"received": True}


@router.get("/orders/{order_no}", response_model=OrderStatusResponse)
async def get_order_status(
    order_no: str,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_async_db),
):
    """Get payment order status. For pending WeChat orders, also query WeChat API."""
    from app.models.enums import PaymentStatus

    order = await payment_service.get_order_by_no(db, order_no)

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    if order.userId != current_user.id:
        raise HTTPException(status_code=403, detail="Access denied")

    # For pending WeChat orders, query WeChat to check if payment completed
    if order.status == PaymentStatus.PENDING and order.paymentChannel == PaymentChannel.WECHAT:
        wechat_result = await wechat_pay.query_order(order_no)
        if wechat_result and wechat_result.get("trade_state") == "SUCCESS":
            transaction_id = wechat_result.get("transaction_id")
            await payment_service.complete_payment(db, order, transaction_id)
            # Refresh order after update
            order = await payment_service.get_order_by_no(db, order_no)
            logger.info(f"Order {order_no} completed via polling")

    return OrderStatusResponse(
        order_no=order.orderNo,
        status=order.status.value,
        tier=order.tier,
        amount=order.amount,
        credits=order.credits,
        payment_channel=order.paymentChannel.value,
        created_at=order.createdAt,
        paid_at=order.paidAt,
        completed_at=order.completedAt,
    )


@router.get("/orders", response_model=list[OrderStatusResponse])
async def list_orders(
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_async_db),
):
    """Get user's payment orders."""
    orders = await payment_service.get_user_orders(db, current_user.id)

    return [
        OrderStatusResponse(
            order_no=order.orderNo,
            status=order.status.value,
            tier=order.tier,
            amount=order.amount,
            credits=order.credits,
            payment_channel=order.paymentChannel.value,
            created_at=order.createdAt,
            paid_at=order.paidAt,
            completed_at=order.completedAt,
        )
        for order in orders
    ]
