from typing import Optional

import stripe

from app.config import settings
from app.core.logger import logger
from app.models.enums import PaymentChannel


def init_stripe():
    """Initialize Stripe with API key."""
    if settings.STRIPE_SECRET_KEY:
        stripe.api_key = settings.STRIPE_SECRET_KEY


def is_configured() -> bool:
    return bool(settings.STRIPE_SECRET_KEY)


def get_price_id(tier: str) -> Optional[str]:
    """Get Stripe Price ID for a tier."""
    price_map = {
        "basic": settings.STRIPE_PRICE_BASIC,
        "standard": settings.STRIPE_PRICE_STANDARD,
        "premium": settings.STRIPE_PRICE_PREMIUM,
    }
    return price_map.get(tier)


async def create_checkout_session(
    order_no: str,
    tier: str,
    user_email: str,
    success_url: str,
    cancel_url: str,
    is_vip: bool = False,
) -> Optional[str]:
    """
    Create Stripe Checkout Session.
    Uses pre-defined Price IDs and applies VIP coupon if applicable.
    Returns: checkout URL or None on failure
    """
    if not is_configured():
        logger.error("Stripe not configured")
        return None

    init_stripe()

    price_id = get_price_id(tier)
    if not price_id:
        logger.error(f"No Stripe Price ID configured for tier: {tier}")
        return None

    try:
        session_params: dict = {
            "payment_method_types": ["alipay", "card"],  # Alipay first as default
            "line_items": [
                {
                    "price": price_id,
                    "quantity": 1,
                },
            ],
            "mode": "payment",
            "success_url": success_url,
            "cancel_url": cancel_url,
            "customer_email": user_email,
            "metadata": {
                "order_no": order_no,
                "tier": tier,
                "payment_channel": PaymentChannel.STRIPE.value,
            },
        }

        # Apply VIP coupon if user is VIP
        if is_vip and settings.STRIPE_VIP_COUPON_ID:
            session_params["discounts"] = [{"coupon": settings.STRIPE_VIP_COUPON_ID}]
            logger.info(f"VIP discount coupon applied for order {order_no}")

        session = stripe.checkout.Session.create(**session_params)

        logger.info(f"Stripe session created: {session.id} for order {order_no}")
        return session.url

    except stripe.StripeError as e:
        logger.error(f"Stripe error: {e}")
        return None


def verify_webhook_signature(payload: bytes, sig_header: str) -> Optional[dict]:
    """Verify Stripe webhook signature and return event."""
    if not settings.STRIPE_WEBHOOK_SECRET:
        logger.error("Stripe webhook secret not configured")
        return None

    init_stripe()

    try:
        event = stripe.Webhook.construct_event(payload, sig_header, settings.STRIPE_WEBHOOK_SECRET)
        return event
    except stripe.SignatureVerificationError as e:
        logger.error(f"Stripe webhook signature verification failed: {e}")
        return None
    except Exception as e:
        logger.error(f"Stripe webhook error: {e}")
        return None
