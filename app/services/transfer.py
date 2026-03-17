"""
Credit transfer service for external API integration
"""

from dataclasses import dataclass
from typing import Optional

import httpx

from app.config import settings
from app.core.logger import logger


@dataclass
class ExternalBalanceResult:
    """Result of querying external balance"""

    success: bool
    credits: Optional[float] = None
    used_quota: Optional[float] = None
    remain_quota: Optional[float] = None
    error: Optional[str] = None


@dataclass
class TransferResult:
    """Result of credit transfer"""

    success: bool
    message: str
    remain_quota: Optional[float] = None
    error: Optional[str] = None


def mask_api_key(api_key: str) -> str:
    """Mask API key, keeping only first 6 and last 4 characters"""
    if len(api_key) <= 10:
        return api_key
    return f"{api_key[:6]}...{api_key[-4:]}"


async def query_external_balance(api_key: str) -> ExternalBalanceResult:
    """
    Query balance from external API (erlich.fun)

    Args:
        api_key: The external API key to query

    Returns:
        ExternalBalanceResult with balance info or error
    """
    masked_key = mask_api_key(api_key)
    logger.info(f"[ExternalBalance] Querying balance for key {masked_key}")

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                f"{settings.ERLICH_API_BASE_URL}/queryCredits",
                json={"apiKey": api_key},
                headers={"Content-Type": "application/json"},
            )

            if response.status_code != 200:
                logger.warning(
                    f"[ExternalBalance] API request failed: "
                    f"key={masked_key}, status={response.status_code}"
                )
                return ExternalBalanceResult(
                    success=False, error=f"API request failed: {response.status_code}"
                )

            data = response.json()

            if not data.get("success"):
                logger.warning(
                    f"[ExternalBalance] Query failed for key {masked_key}: response={data}"
                )
                return ExternalBalanceResult(
                    success=False, error="查询失败，请检查 API Key 是否正确"
                )

            credits = float(data.get("credits", 0))
            used_quota = float(data.get("usedQuota", 0))
            remain_quota = credits - used_quota

            logger.info(
                f"[ExternalBalance] Query success: key={masked_key}, "
                f"credits=${credits:.2f}, used=${used_quota:.2f}, remain=${remain_quota:.2f}"
            )

            return ExternalBalanceResult(
                success=True, credits=credits, used_quota=used_quota, remain_quota=remain_quota
            )

    except httpx.TimeoutException:
        logger.error(f"[ExternalBalance] Timeout querying key {masked_key}")
        return ExternalBalanceResult(success=False, error="查询超时，请稍后重试")
    except Exception as e:
        logger.error(f"[ExternalBalance] Exception for key {masked_key}: {e}", exc_info=True)
        return ExternalBalanceResult(success=False, error=str(e))


async def deduct_external_credits(api_key: str, amount: float) -> TransferResult:
    """
    Deduct credits from external API account

    Args:
        api_key: The external API key to deduct from
        amount: Amount to deduct (in USD)

    Returns:
        TransferResult with success status or error
    """
    masked_key = mask_api_key(api_key)
    logger.info(f"[ExternalDeduct] Starting deduct: key={masked_key}, amount=${amount:.2f}")

    if not settings.ERLICH_API_KEY:
        logger.error("[ExternalDeduct] ERLICH_API_KEY not configured")
        return TransferResult(
            success=False, message="服务配置错误", error="ERLICH_API_KEY not configured"
        )

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                f"{settings.ERLICH_API_BASE_URL}/direct-recharge-api-token/deduct",
                json={"apikey": api_key, "amount": amount},
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {settings.ERLICH_API_KEY}",
                },
            )

            logger.info(
                f"[ExternalDeduct] API response: key={masked_key}, status={response.status_code}"
            )

            # ✅ 增强：记录完整响应用于调试
            try:
                data = response.json()
                logger.info(
                    f"[ExternalDeduct] Response data: key={masked_key}, "
                    f"success={data.get('success')}, message={data.get('message')}, "
                    f"remainQuotaInUsd={data.get('remainQuotaInUsd')}"
                )
            except Exception as json_error:
                logger.error(
                    f"[ExternalDeduct] Failed to parse response JSON: key={masked_key}, "
                    f"status={response.status_code}, error={json_error}, "
                    f"raw_text={response.text[:200]}"
                )
                return TransferResult(
                    success=False,
                    message="转移失败：无法解析外部 API 响应",
                )

            if not data.get("success"):
                logger.warning(
                    f"[ExternalDeduct] Deduct failed: key={masked_key}, "
                    f"amount=${amount:.2f}, message={data.get('message')}, "
                    f"remain=${data.get('remainQuotaInUsd')}"
                )
                return TransferResult(
                    success=False,
                    message=data.get("message", "转移失败"),
                    remain_quota=data.get("remainQuotaInUsd"),
                )

            # ✅ 增强：验证返回的剩余额度是否合理
            remain_quota = data.get("remainQuotaInUsd")
            if remain_quota is None:
                logger.warning(
                    f"[ExternalDeduct] Success but no remainQuotaInUsd in response: "
                    f"key={masked_key}, response={data}"
                )

            logger.info(
                f"[ExternalDeduct] Deduct success: key={masked_key}, "
                f"amount=${amount:.2f}, remain=${remain_quota}"
            )

            return TransferResult(
                success=True,
                message=f"成功转移 ${amount:.2f}",
                remain_quota=remain_quota,
            )

    except httpx.TimeoutException:
        logger.error(f"[ExternalDeduct] Timeout: key={masked_key}, amount=${amount:.2f}")
        return TransferResult(success=False, message="转移超时，请稍后重试")
    except Exception as e:
        logger.error(
            f"[ExternalDeduct] Exception: key={masked_key}, amount=${amount:.2f}, error={e}",
            exc_info=True,
        )
        return TransferResult(success=False, message="转移失败，请稍后重试", error=str(e))
