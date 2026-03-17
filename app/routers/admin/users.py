from decimal import Decimal
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.core.logger import logger
from app.database import get_db
from app.dependencies import get_admin_user
from app.models.enums import Role, UserStatus
from app.models.user import User
from app.schemas.user import AdminUserUpdate, UserResponse

router = APIRouter()


class UserListResponse(UserResponse):
    credits: Decimal
    monthlyQuota: Decimal
    usedQuotaMonthly: Decimal

    class Config:
        from_attributes = True


class PaginatedUsersResponse(BaseModel):
    items: List[UserListResponse]
    total: int


@router.get("", response_model=PaginatedUsersResponse)
async def list_users(
    status: Optional[UserStatus] = None,
    role: Optional[Role] = None,
    search: Optional[str] = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=1000),
    admin_user: User = Depends(get_admin_user),
    db: Session = Depends(get_db),
):
    """List all users (admin only)"""
    logger.debug(
        f"[Admin] List users: admin={admin_user.email}, "
        f"status={status}, role={role}, search={search}, page={page}"
    )

    query = db.query(User)

    if status:
        query = query.filter(User.status == status)
    if role:
        query = query.filter(User.role == role)
    if search:
        query = query.filter((User.email.contains(search)) | (User.name.contains(search)))

    total = query.count()
    skip = (page - 1) * page_size
    users = query.order_by(User.createdAt.desc()).offset(skip).limit(page_size).all()

    return PaginatedUsersResponse(
        items=[UserListResponse.model_validate(u) for u in users], total=total
    )


@router.get("/{user_id}", response_model=UserListResponse)
async def get_user(
    user_id: str, admin_user: User = Depends(get_admin_user), db: Session = Depends(get_db)
):
    """Get a specific user (admin only)"""
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    return UserListResponse.model_validate(user)


@router.patch("/{user_id}", response_model=UserListResponse)
async def update_user(
    user_id: str,
    request: AdminUserUpdate,
    admin_user: User = Depends(get_admin_user),
    db: Session = Depends(get_db),
):
    """Update a user (admin only)"""
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        logger.warning(f"[Admin] Update user failed: user {user_id} not found")
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    # Prevent demoting super admin unless by another super admin
    if user.role == Role.SUPER_ADMIN and admin_user.role != Role.SUPER_ADMIN:
        logger.warning(
            f"[Admin] Forbidden: admin {admin_user.email} tried to modify super admin {user.email}"
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Cannot modify super admin"
        )

    update_data = request.model_dump(exclude_unset=True)

    # Log the changes being made
    changes = []
    for key, value in update_data.items():
        old_value = getattr(user, key, None)
        if old_value != value:
            changes.append(f"{key}: {old_value} → {value}")
        setattr(user, key, value)

    if changes:
        logger.info(
            f"[Admin] User updated: admin={admin_user.email}, "
            f"target={user.email} ({user_id}), changes=[{', '.join(changes)}]"
        )

    db.commit()
    db.refresh(user)

    return UserListResponse.model_validate(user)


@router.post("/{user_id}/add-credits")
async def add_credits(
    user_id: str,
    amount: Decimal,
    description: Optional[str] = None,
    admin_user: User = Depends(get_admin_user),
    db: Session = Depends(get_db),
):
    """Add credits to a user's account (admin only)"""
    from app.models.enums import TransactionStatus, TransactionType
    from app.models.transaction import CreditTransaction

    logger.info(
        f"[Admin] Adding credits: admin={admin_user.email}, target_user={user_id}, amount=${amount}"
    )

    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        logger.warning(f"[Admin] Add credits failed: user {user_id} not found")
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    balance_before = user.credits

    # Use atomic SQL update to avoid race conditions
    update_result = db.execute(
        update(User).where(User.id == user_id).values(credits=User.credits + amount)
    )

    if update_result.rowcount == 0:
        logger.error(f"[Admin] Add credits failed: no rows updated for user {user_id}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to update credits",
        )

    # Refresh to get actual new balance
    db.refresh(user)
    balance_after = user.credits

    # Record transaction
    remark = description or f"Admin credit adjustment by {admin_user.email}"
    transaction = CreditTransaction(
        userId=user_id,
        type=TransactionType.ADJUSTMENT,
        status=TransactionStatus.SUCCESS,
        amount=amount,
        balanceBefore=balance_before,
        balanceAfter=balance_after,
        remark=remark,
    )
    db.add(transaction)
    db.commit()

    logger.info(
        f"[Admin] Credits added successfully: admin={admin_user.email}, "
        f"target={user.email} ({user_id}), amount=${amount}, "
        f"before=${balance_before}, after=${balance_after}"
    )

    return {"credits": user.credits}


@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_user(
    user_id: str, admin_user: User = Depends(get_admin_user), db: Session = Depends(get_db)
):
    """Delete a user (admin only)"""
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        logger.warning(f"[Admin] Delete user failed: user {user_id} not found")
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    if user.role == Role.SUPER_ADMIN:
        logger.warning(
            f"[Admin] Forbidden: admin {admin_user.email} tried to delete super admin {user.email}"
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Cannot delete super admin"
        )

    user_email = user.email
    db.delete(user)
    db.commit()

    logger.info(
        f"[Admin] User deleted: admin={admin_user.email}, deleted_user={user_email} ({user_id})"
    )
