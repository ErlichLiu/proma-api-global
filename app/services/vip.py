from datetime import datetime
from decimal import Decimal
from typing import Optional

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.configs.payment import VIP_THRESHOLD_USD
from app.core.logger import logger
from app.models.user import User


def _mask_api_key(api_key: str) -> str:
    """Mask API key for logging."""
    if len(api_key) <= 10:
        return api_key
    return f"{api_key[:6]}...{api_key[-4:]}"


async def query_oneapi_credits(api_key: str) -> Optional[dict]:
    """Query OneAPI for API key usage info."""
    masked_key = _mask_api_key(api_key)

    if not settings.ONE_API_URL or not settings.ONEAPI_ACCESS_TOKEN:
        logger.warning("[VIP] OneAPI not configured (URL or ACCESS_TOKEN missing)")
        return None

    try:
        url = f"{settings.ONE_API_URL}/api/token/search"
        logger.debug(f"[VIP] Querying OneAPI for key {masked_key}")

        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(
                url,
                params={"keyword": "", "token": api_key},
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {settings.ONEAPI_ACCESS_TOKEN}",
                    "New-Api-User": "1",
                },
            )

            if response.status_code != 200:
                logger.warning(
                    f"[VIP] OneAPI request failed: key={masked_key}, status={response.status_code}"
                )
                return None

            data = response.json()
            if data.get("data") and len(data["data"]) > 0:
                logger.debug(f"[VIP] OneAPI query success: key={masked_key}")
                return data["data"][0]

            logger.info(f"[VIP] No data found for key {masked_key}")
            return None

    except httpx.ConnectError as e:
        logger.error(f"[VIP] OneAPI connection error: key={masked_key}, error={e}")
        return None
    except httpx.TimeoutException:
        logger.error(f"[VIP] OneAPI timeout: key={masked_key}")
        return None
    except Exception as e:
        logger.error(f"[VIP] OneAPI exception: key={masked_key}, error={e}", exc_info=True)
        return None


async def check_vip_status(api_key: str) -> tuple[bool, Decimal]:
    """
    Check if API key qualifies for VIP status.
    Returns: (is_vip, used_quota_usd)
    """
    masked_key = _mask_api_key(api_key)
    result = await query_oneapi_credits(api_key)

    if not result:
        logger.info(f"[VIP] No OneAPI data for key {masked_key}, not VIP")
        return False, Decimal("0")

    # Verify API key matches
    result_key = f"sk-{result.get('key', '')}"
    if result_key != api_key:
        logger.warning(
            f"[VIP] API key mismatch: provided={masked_key}, returned={_mask_api_key(result_key)}"
        )
        return False, Decimal("0")

    # Calculate used quota in USD (OneAPI stores as tokens, 500000 = $1)
    used_quota = result.get("used_quota", 0)
    used_quota_usd = Decimal(str(used_quota)) / Decimal("500000")

    is_vip = used_quota_usd >= VIP_THRESHOLD_USD

    logger.info(
        f"[VIP] Status check: key={masked_key}, used=${used_quota_usd:.2f}, "
        f"threshold=${VIP_THRESHOLD_USD}, is_vip={is_vip}"
    )

    return is_vip, used_quota_usd


async def apply_vip_discount(user: User, api_key: str, db: AsyncSession) -> tuple[bool, str]:
    """
    Verify and apply VIP discount to user account.
    Returns: (success, message)
    """
    masked_key = _mask_api_key(api_key)
    logger.info(f"[VIP] Applying VIP discount: user={user.id}, key={masked_key}")

    # Re-fetch user from async session to ensure it's attached
    result = await db.execute(select(User).where(User.id == user.id))
    db_user = result.scalar_one_or_none()
    if not db_user:
        logger.error(f"[VIP] User not found: {user.id}")
        return False, "用户不存在"

    # Already VIP
    if db_user.discountLevel >= 1:
        logger.info(f"[VIP] User {user.id} already VIP (discountLevel={db_user.discountLevel})")
        return True, "您已是 VIP 用户"

    is_vip, used_quota = await check_vip_status(api_key)

    if is_vip:
        db_user.discountLevel = 1
        db_user.vipVerifiedAt = datetime.utcnow()
        db_user.vipSourceKey = api_key
        await db.commit()
        logger.info(
            f"[VIP] VIP applied successfully: user={user.id}, "
            f"key={masked_key}, used=${used_quota:.2f}"
        )
        return True, f"VIP 验证成功！已使用额度 ${used_quota:.2f}，享受 10% 折扣"

    logger.info(
        f"[VIP] VIP not qualified: user={user.id}, key={masked_key}, "
        f"used=${used_quota:.2f}, required=${VIP_THRESHOLD_USD}"
    )
    return False, f"未达到 VIP 标准（需已使用 ≥$120，当前 ${used_quota:.2f}）"
