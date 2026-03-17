from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.core.logger import logger
from app.database import get_db
from app.dependencies import get_current_active_user
from app.models.enums import TransactionStatus, TransactionType
from app.models.transaction import CreditTransaction
from app.models.user import User
from app.schemas.user import BillingInfo, UserResponse, UserUpdate
from app.services.subscription import get_subscription_remaining
from app.services.transfer import (
    deduct_external_credits,
    mask_api_key,
    query_external_balance,
)
from app.services.usage import check_balance_sufficient, reset_monthly_quota_if_needed

router = APIRouter()


# Request/Response schemas for transfer
class QueryExternalBalanceRequest(BaseModel):
    apiKey: str = Field(..., min_length=1)


class QueryExternalBalanceResponse(BaseModel):
    credits: float
    usedQuota: float
    remainQuotaInUsd: float


class TransferCreditsRequest(BaseModel):
    apiKey: str = Field(..., min_length=1)
    amount: float = Field(..., gt=0)


class TransferCreditsResponse(BaseModel):
    success: bool
    message: str
    newBalance: float | None = None
    credits: float | None = None


class CheckBalanceResponse(BaseModel):
    """Response for balance pre-check"""

    sufficient: bool
    message: str
    credits: float
    billingMode: str


@router.get("/profile", response_model=UserResponse)
async def get_profile(current_user: User = Depends(get_current_active_user)):
    """Get current user's profile"""
    return UserResponse.model_validate(current_user)


@router.patch("/profile", response_model=UserResponse)
async def update_profile(
    request: UserUpdate,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """Update current user's profile"""
    update_data = request.model_dump(exclude_unset=True)

    for key, value in update_data.items():
        setattr(current_user, key, value)

    db.commit()
    db.refresh(current_user)

    return UserResponse.model_validate(current_user)


@router.get("/billing", response_model=BillingInfo)
async def get_billing(
    current_user: User = Depends(get_current_active_user), db: Session = Depends(get_db)
):
    """Get current user's billing information"""
    # Reset quota if needed
    reset_monthly_quota_if_needed(db, current_user)
    db.refresh(current_user)

    # 获取订阅额度汇总
    from app.services.subscription import get_active_subscriptions

    active_subs = get_active_subscriptions(db, current_user.id)
    sub_total = Decimal("0")
    sub_used = Decimal("0")
    for sub in active_subs:
        sub_total += sub.quota
        sub_used += sub.usedQuota

    billing = BillingInfo.model_validate(current_user)
    billing.subscriptionQuotaTotal = sub_total
    billing.subscriptionQuotaUsed = sub_used
    billing.subscriptionQuotaRemaining = max(Decimal("0"), sub_total - sub_used)
    billing.hasActiveSubscription = len(active_subs) > 0

    return billing


@router.get("/check-balance", response_model=CheckBalanceResponse)
async def check_balance(
    current_user: User = Depends(get_current_active_user), db: Session = Depends(get_db)
):
    """
    Pre-check if user has sufficient balance before starting Flow Agent.

    This endpoint checks if the user's balance is above the minimum threshold (0.5 USD).
    It should be called before each Flow Agent request to warn users about low balance.

    Returns:
        - sufficient: Whether balance is above threshold
        - message: Error message if balance is insufficient
        - credits: Current balance amount
        - billingMode: User's billing mode (PREPAID or SUBSCRIPTION)
    """
    # Reset quota if needed (for subscription users)
    reset_monthly_quota_if_needed(db, current_user)
    db.refresh(current_user)

    is_sufficient, message = check_balance_sufficient(current_user, db=db)

    # Get current balance based on billing mode (包含订阅额度)
    sub_remaining = float(get_subscription_remaining(db, current_user.id))
    if current_user.billingMode.value == "PREPAID":
        current_balance = float(current_user.credits) + sub_remaining
    else:
        current_balance = float(current_user.monthlyQuota - current_user.usedQuotaMonthly)

    return CheckBalanceResponse(
        sufficient=is_sufficient,
        message=message,
        credits=current_balance,
        billingMode=current_user.billingMode.value,
    )


@router.post("/query-external-balance", response_model=QueryExternalBalanceResponse)
async def query_external_balance_endpoint(
    request: QueryExternalBalanceRequest, current_user: User = Depends(get_current_active_user)
):
    """Query balance from external API (DeepClaude)"""
    result = await query_external_balance(request.apiKey)

    if not result.success:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=result.error or "查询失败"
        )

    return QueryExternalBalanceResponse(
        credits=result.credits or 0,
        usedQuota=result.used_quota or 0,
        remainQuotaInUsd=result.remain_quota or 0,
    )


@router.post("/transfer-credits", response_model=TransferCreditsResponse)
async def transfer_credits_endpoint(
    request: TransferCreditsRequest,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """Transfer credits from external API account to user's account"""
    user_id = current_user.id
    balance_before = float(current_user.credits)

    logger.info(
        f"[Transfer] Starting transfer for user {user_id}: "
        f"amount=${request.amount:.2f}, balance_before=${balance_before:.2f}"
    )

    # Create pending transaction
    transaction = CreditTransaction(
        userId=user_id,
        type=TransactionType.TRANSFER_IN,
        status=TransactionStatus.PENDING,
        amount=Decimal(str(request.amount)),
        balanceBefore=Decimal(str(balance_before)),
        balanceAfter=Decimal(str(balance_before)),  # Will update on success
        sourceApiKey=mask_api_key(request.apiKey),
        remark="从 DeepClaude 转移额度",
    )
    db.add(transaction)
    db.commit()
    db.refresh(transaction)

    logger.info(f"[Transfer] Created pending transaction {transaction.id} for user {user_id}")

    try:
        # Call external API to deduct credits
        result = await deduct_external_credits(request.apiKey, request.amount)

        if not result.success:
            # Update transaction to failed
            logger.warning(f"[Transfer] External API failed for user {user_id}: {result.message}")
            transaction.status = TransactionStatus.FAILED
            transaction.remark = result.message
            db.commit()

            return TransferCreditsResponse(
                success=False, message=result.message, credits=result.remain_quota
            )

        # Success - use atomic SQL update to avoid ORM state issues
        logger.info(
            f"[Transfer] External API success for user {user_id}, updating credits with atomic SQL"
        )

        # Atomic update: credits = credits + amount
        # This avoids issues with expired/detached ORM objects
        update_result = db.execute(
            update(User)
            .where(User.id == user_id)
            .values(credits=User.credits + Decimal(str(request.amount)))
        )

        logger.info(f"[Transfer] SQL update affected {update_result.rowcount} row(s)")

        if update_result.rowcount == 0:
            logger.error(f"[Transfer] CRITICAL: No rows updated for user {user_id}!")
            transaction.status = TransactionStatus.FAILED
            transaction.remark = "用户余额更新失败"
            db.commit()
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="转移失败，请稍后重试",
            )

        # Refresh to get the actual new balance from database
        db.refresh(current_user)
        balance_after = float(current_user.credits)

        logger.info(
            f"[Transfer] User {user_id} credits updated: "
            f"before=${balance_before:.2f}, after=${balance_after:.2f}, "
            f"expected=${balance_before + request.amount:.2f}"
        )

        # Verify the update was correct
        expected_balance = balance_before + request.amount
        if abs(balance_after - expected_balance) > 0.0001:
            logger.warning(
                f"[Transfer] Balance mismatch for user {user_id}: "
                f"expected=${expected_balance:.2f}, actual=${balance_after:.2f}. "
                f"This may indicate concurrent modifications."
            )

        # Update transaction status
        transaction.status = TransactionStatus.SUCCESS
        transaction.balanceAfter = Decimal(str(balance_after))

        db.commit()

        logger.info(
            f"[Transfer] Transfer completed for user {user_id}: "
            f"transaction={transaction.id}, newBalance=${balance_after:.2f}"
        )

        return TransferCreditsResponse(
            success=True,
            message=f"成功转移 ${request.amount:.2f}",
            newBalance=balance_after,
            credits=result.remain_quota,
        )

    except HTTPException:
        raise
    except Exception as e:
        # Update transaction to failed
        logger.error(f"[Transfer] Exception for user {user_id}: {e}", exc_info=True)
        transaction.status = TransactionStatus.FAILED
        transaction.remark = str(e)
        db.commit()

        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="转移失败，请稍后重试"
        )
