from datetime import datetime, timedelta
from typing import Optional

from jose import JWTError, jwt

from app.config import settings
from app.core.logger import logger
from app.models.user import User


def create_access_token(user: User) -> str:
    """Create JWT access token for user"""
    expire = datetime.utcnow() + timedelta(days=settings.ACCESS_TOKEN_EXPIRE_DAYS)
    payload = {
        "sub": user.id,
        "email": user.email,
        "role": user.role.value,
        "status": user.status.value,
        "exp": expire,
        "type": "access",  # Token 类型标识
    }
    token = jwt.encode(payload, settings.AUTH_SECRET, algorithm="HS256")
    logger.debug(
        f"[Auth] Access token created for user {user.id} ({user.email}), expires at {expire}"
    )
    return token


def create_refresh_token(user: User) -> str:
    """Create JWT refresh token for user.

    Refresh token 有更长的有效期，用于静默刷新 access token。
    """
    expire = datetime.utcnow() + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)
    payload = {
        "sub": user.id,
        "email": user.email,
        "exp": expire,
        "type": "refresh",  # Token 类型标识
    }
    token = jwt.encode(payload, settings.AUTH_SECRET, algorithm="HS256")
    logger.debug(
        f"[Auth] Refresh token created for user {user.id} ({user.email}), expires at {expire}"
    )
    return token


def decode_token(token: str) -> dict:
    """Decode and verify JWT token"""
    try:
        payload = jwt.decode(token, settings.AUTH_SECRET, algorithms=["HS256"])
        logger.debug(f"[Auth] Token decoded successfully for user {payload.get('sub')}")
        return payload
    except JWTError as e:
        logger.warning(f"[Auth] Token decode failed: {e}")
        raise


def verify_refresh_token(token: str) -> Optional[dict]:
    """Verify a refresh token and return its payload.

    Returns None if token is invalid or not a refresh token.
    """
    try:
        payload = jwt.decode(token, settings.AUTH_SECRET, algorithms=["HS256"])

        # 验证是 refresh token 类型
        if payload.get("type") != "refresh":
            logger.warning(f"[Auth] Token is not a refresh token, type: {payload.get('type')}")
            return None

        logger.debug(f"[Auth] Refresh token verified for user {payload.get('sub')}")
        return payload
    except JWTError as e:
        logger.warning(f"[Auth] Refresh token verification failed: {e}")
        return None
