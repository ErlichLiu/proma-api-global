import time
from typing import Optional, Tuple

from fastapi import Depends, Header, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from sqlalchemy.orm import Session

from app.config import settings
from app.core.auth_cache import (
    CachedApiKeyProxy,
    CachedAuthEntry,
    CachedUserProxy,
    get_cached_auth,
    set_auth_cache,
)
from app.core.logger import logger
from app.database import get_db
from app.models.api_key import ApiKey
from app.models.enums import Role, UserStatus
from app.models.user import User
from app.services.api_key import validate_api_key

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login", auto_error=False)


async def get_current_user(
    token: Optional[str] = Depends(oauth2_scheme), db: Session = Depends(get_db)
) -> User:
    """Get current authenticated user from JWT token"""
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        payload = jwt.decode(token, settings.AUTH_SECRET, algorithms=["HS256"])
        user_id: str = payload.get("sub")
        if user_id is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid token",
            )
    except JWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token",
        )

    user = db.query(User).filter(User.id == user_id).first()
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found",
        )

    return user


async def get_current_active_user(current_user: User = Depends(get_current_user)) -> User:
    """Get current user and verify they are approved"""
    if current_user.status != UserStatus.APPROVED:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User is not approved",
        )
    return current_user


async def get_admin_user(current_user: User = Depends(get_current_active_user)) -> User:
    """Get current user and verify they are admin or super admin"""
    if current_user.role not in [Role.ADMIN, Role.SUPER_ADMIN]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin access required",
        )
    return current_user


async def get_super_admin_user(current_user: User = Depends(get_current_active_user)) -> User:
    """Get current user and verify they are super admin"""
    if current_user.role != Role.SUPER_ADMIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Super admin access required",
        )
    return current_user


async def get_optional_user(
    token: Optional[str] = Depends(oauth2_scheme), db: Session = Depends(get_db)
) -> Optional[User]:
    """Get current user if authenticated, otherwise return None"""
    if not token:
        return None

    try:
        payload = jwt.decode(token, settings.AUTH_SECRET, algorithms=["HS256"])
        user_id: str = payload.get("sub")
        if user_id is None:
            return None
    except JWTError:
        return None

    return db.query(User).filter(User.id == user_id).first()


# ============================================================================
# API Key Authentication (for Anthropic SDK compatibility)
# ============================================================================


def _try_cached_api_key_auth(db: Session, key: str) -> Optional[Tuple[object, object]]:
    """
    尝试通过缓存验证 API Key（零 DB 查询）。
    缓存未命中时走数据库查询并填充缓存。

    Returns:
        (user_or_proxy, api_key_or_proxy) 或 None
    """
    # 缓存命中 → 返回代理对象（不查数据库）
    cached = get_cached_auth(key)
    if cached:
        logger.debug(f"[Auth] Cache hit | key_id={cached.api_key_id}")
        return CachedUserProxy(cached), CachedApiKeyProxy(cached)

    # 缓存未命中 → 查数据库
    api_key_obj = validate_api_key(db, key)
    if not api_key_obj:
        return None

    user = api_key_obj.user  # 触发 lazy load

    # 填充缓存
    set_auth_cache(
        key,
        CachedAuthEntry(
            api_key_id=api_key_obj.id,
            api_key_key=key,
            api_key_type=api_key_obj.type,
            api_key_status=api_key_obj.status,
            api_key_expires_at=api_key_obj.expiresAt,
            user_id=user.id,
            user_status=user.status,
            user_credits=user.credits,
            cached_at=time.time(),
        ),
    )

    return user, api_key_obj


async def get_user_from_api_key(
    x_api_key: Optional[str] = Header(None, alias="X-Api-Key"),
    authorization: Optional[str] = Header(None),
    db: Session = Depends(get_db),
) -> Tuple[User, Optional[ApiKey]]:
    """
    Authenticate user via X-Api-Key header or Authorization Bearer token.

    Supported authentication methods (in priority order):
    1. X-Api-Key header: `X-Api-Key: pk_xxxxx` (Anthropic SDK style)
    2. Authorization Bearer API Key: `Authorization: Bearer pk_xxxxx` (OpenAI SDK style)
    3. Authorization Bearer JWT: `Authorization: Bearer eyJhbG...` (JWT token)

    Agent 模式下同一 session 多次请求使用相同 API Key，
    缓存命中时返回代理对象（零 DB 查询），仅在 usage recording 时重新加载。

    Returns:
        Tuple of (User, ApiKey or None). ApiKey is None when using JWT auth.

    Raises:
        HTTPException 401 if authentication fails
    """
    api_key_obj = None
    user = None

    # Try X-Api-Key first (for Anthropic SDK compatibility)
    if x_api_key:
        result = _try_cached_api_key_auth(db, x_api_key)
        if result:
            user, api_key_obj = result

    # Fall back to Authorization Bearer token
    if not user and authorization:
        if authorization.startswith("Bearer "):
            token = authorization[7:]

            # Check if token is an API KEY (pk_ prefix) - for OpenAI SDK compatibility
            if token.startswith("pk_"):
                result = _try_cached_api_key_auth(db, token)
                if result:
                    user, api_key_obj = result
            else:
                # Try JWT decode for regular Bearer tokens (not cached)
                try:
                    payload = jwt.decode(token, settings.AUTH_SECRET, algorithms=["HS256"])
                    user_id: str = payload.get("sub")
                    if user_id:
                        user = db.query(User).filter(User.id == user_id).first()
                except JWTError:
                    pass

    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid API key or token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Check user status
    if user.status != UserStatus.APPROVED:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User is not approved",
        )

    return user, api_key_obj


async def get_active_user_from_api_key(
    auth_result: Tuple[User, Optional[ApiKey]] = Depends(get_user_from_api_key),
) -> User:
    """
    Get authenticated user from API key or JWT token.
    Use this when you only need the user and don't need the API key object.
    """
    user, _ = auth_result
    return user


async def get_user_and_api_key(
    auth_result: Tuple[User, Optional[ApiKey]] = Depends(get_user_from_api_key),
) -> Tuple[User, Optional[ApiKey]]:
    """
    Get authenticated user and API key (if used).
    Use this when you need to track API key usage.
    """
    return auth_result
