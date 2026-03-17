"""新手奖励发放服务

处理新用户首次登录时的奖励发放逻辑。
"""

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.configs.welcome_bonus import WELCOME_BONUS_CONFIG
from app.core.logger import logger
from app.models.enums import TransactionStatus, TransactionType
from app.models.transaction import CreditTransaction
from app.models.user import User


def grant_welcome_bonus(user: User, db: Session) -> bool:
    """为新用户发放首次登录奖励

    Uses atomic SQL update with WHERE hasReceivedWelcomeBonus = False
    to prevent double-grant on concurrent logins.

    Args:
        user: 用户对象
        db: 数据库会话

    Returns:
        bool: True if bonus granted, False if already received or disabled

    Raises:
        Exception: 数据库操作失败时抛出异常
    """
    # 检查是否启用新手奖励
    if not WELCOME_BONUS_CONFIG.enabled:
        logger.debug(f"Welcome bonus disabled | user_id={user.id}")
        return False

    # 快速检查（非锁定，仅跳过明显已发放的情况）
    if user.hasReceivedWelcomeBonus:
        logger.debug(f"Welcome bonus already received | user_id={user.id}")
        return False

    # 获取奖励金额
    bonus_amount = WELCOME_BONUS_CONFIG.amount

    try:
        # 记录发放前的余额
        balance_before = user.credits

        # Atomic update: only succeeds if hasReceivedWelcomeBonus is still False
        # This prevents double-grant on concurrent login requests
        result = db.execute(
            update(User)
            .where(User.id == user.id, User.hasReceivedWelcomeBonus == False)  # noqa: E712
            .values(
                credits=User.credits + bonus_amount,
                hasReceivedWelcomeBonus=True,
            )
        )

        if result.rowcount == 0:
            # Another concurrent request already granted the bonus
            logger.debug(f"Welcome bonus already granted concurrently | user_id={user.id}")
            return False

        # 创建交易记录
        transaction = CreditTransaction(
            userId=user.id,
            type=TransactionType.WELCOME_BONUS,
            status=TransactionStatus.SUCCESS,
            amount=bonus_amount,
            balanceBefore=balance_before,
            balanceAfter=balance_before + bonus_amount,
            remark="New user welcome bonus - First login reward",
        )
        db.add(transaction)

        # 提交事务
        db.commit()

        logger.info(
            f"Welcome bonus granted | user_id={user.id} | email={user.email} | "
            f"amount={bonus_amount} | balance_before={balance_before} | "
            f"balance_after={balance_before + bonus_amount}"
        )

        return True

    except Exception as e:
        db.rollback()
        logger.error(f"Failed to grant welcome bonus | user_id={user.id} | error={str(e)}")
        raise
