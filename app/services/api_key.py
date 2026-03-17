import secrets
import string
from datetime import datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy.orm import Session

from app.core.logger import logger
from app.models.api_key import ApiKey, ApiKeyUsageLog
from app.models.enums import ApiKeyStatus, ApiKeyType
from app.models.user import User
from app.services.subscription import deduct_from_subscriptions

# Alphanumeric characters only (no symbols)
API_KEY_ALPHABET = string.ascii_letters + string.digits


def generate_api_key() -> str:
    """Generate a unique API key with 'pk_' prefix using alphanumeric characters only."""
    # Generate 43 characters to match the original token_urlsafe(32) length
    key_body = "".join(secrets.choice(API_KEY_ALPHABET) for _ in range(43))
    return f"pk_{key_body}"


def create_api_key(
    db: Session,
    user: User,
    name: str,
    key_type: ApiKeyType = ApiKeyType.CUSTOM,
    description: Optional[str] = None,
    expires_at: Optional[datetime] = None,
) -> ApiKey:
    """
    Create a new API key for a user.

    Args:
        db: Database session
        user: User who owns the key
        name: Display name for the key
        key_type: SYSTEM or CUSTOM
        description: Optional description
        expires_at: Optional expiration date

    Returns:
        Created ApiKey instance
    """
    key = generate_api_key()

    api_key = ApiKey(
        userId=user.id,
        name=name,
        description=description,
        key=key,
        type=key_type,
        status=ApiKeyStatus.ACTIVE,
        expiresAt=expires_at,
    )

    db.add(api_key)
    db.commit()
    db.refresh(api_key)

    logger.info(
        f"[ApiKey] Created {key_type.value} key | "
        f"user_id={user.id} | key_id={api_key.id} | name={name}"
    )

    return api_key


def get_or_create_system_key(db: Session, user: User) -> ApiKey:
    """
    Get existing SYSTEM API key for user, or create one if not exists.
    Used by Electron app to get the internal API key.

    Args:
        db: Database session
        user: User who needs the system key

    Returns:
        ApiKey instance (existing or newly created)
    """
    # Check for existing active system key
    existing_key = (
        db.query(ApiKey)
        .filter(
            ApiKey.userId == user.id,
            ApiKey.type == ApiKeyType.SYSTEM,
            ApiKey.status == ApiKeyStatus.ACTIVE,
        )
        .first()
    )

    if existing_key:
        logger.debug(f"[ApiKey] Found existing system key for user {user.id}")
        return existing_key

    # Create new system key
    return create_api_key(
        db=db,
        user=user,
        name="Proma System Key",
        key_type=ApiKeyType.SYSTEM,
        description="Auto-generated key for Proma internal use",
    )


def validate_api_key(db: Session, key: str) -> Optional[ApiKey]:
    """
    Validate an API key and return the associated ApiKey if valid.

    Args:
        db: Database session
        key: The API key string to validate

    Returns:
        ApiKey if valid and active, None otherwise
    """
    api_key = db.query(ApiKey).filter(ApiKey.key == key).first()

    if not api_key:
        logger.warning("[ApiKey] Invalid key attempted")
        return None

    # Check status
    if api_key.status != ApiKeyStatus.ACTIVE:
        logger.warning(
            f"[ApiKey] Inactive key used | key_id={api_key.id} | status={api_key.status}"
        )
        return None

    # Check expiration
    if api_key.expiresAt and api_key.expiresAt < datetime.utcnow():
        # Auto-update status to expired
        api_key.status = ApiKeyStatus.EXPIRED
        db.commit()
        logger.warning(f"[ApiKey] Expired key used | key_id={api_key.id}")
        return None

    return api_key


def record_api_key_usage(
    db: Session,
    api_key: ApiKey,
    user: User,
    endpoint: str,
    model_id: Optional[str] = None,
    input_tokens: int = 0,
    output_tokens: int = 0,
    cache_creation_input_tokens: int = 0,
    cache_read_input_tokens: int = 0,
    total_cost: Decimal = Decimal("0"),
    request_body: Optional[str] = None,
    response_status: Optional[int] = None,
    error_message: Optional[str] = None,
    duration_ms: Optional[int] = None,
    ip_address: Optional[str] = None,
    user_agent: Optional[str] = None,
) -> Optional[ApiKeyUsageLog]:
    """
    Record API key usage and deduct from user balance.

    支持缓存代理对象：当传入 CachedApiKeyProxy / CachedUserProxy 时，
    自动从数据库按 PK 重新加载真实对象，并在写入后更新缓存 credits。
    """
    from app.core.auth_cache import (
        CachedApiKeyProxy,
        CachedUserProxy,
        invalidate_subscription_cache,
        update_cached_credits,
    )

    # 缓存代理 → 从 DB 按 PK 重新加载（在 streaming 完成后执行，不影响首字延迟）
    cache_key: Optional[str] = None
    if isinstance(api_key, CachedApiKeyProxy):
        cache_key = api_key._cache_key
        api_key = db.get(ApiKey, api_key.id)
        if not api_key:
            logger.error("[ApiKey] Failed to reload cached api_key from DB")
            return None
    if isinstance(user, CachedUserProxy):
        user = db.get(User, user.id)
        if not user:
            logger.error("[ApiKey] Failed to reload cached user from DB")
            return None

    # Create usage log
    usage_log = ApiKeyUsageLog(
        apiKeyId=api_key.id,
        userId=user.id,
        endpoint=endpoint,
        modelId=model_id,
        inputTokens=input_tokens,
        outputTokens=output_tokens,
        cacheCreationInputTokens=cache_creation_input_tokens,
        cacheReadInputTokens=cache_read_input_tokens,
        totalCost=total_cost,
        requestBody=request_body,
        responseStatus=response_status,
        errorMessage=error_message,
        durationMs=duration_ms,
        ipAddress=ip_address,
        userAgent=user_agent,
    )
    db.add(usage_log)

    # Update API key statistics
    api_key.lastUsedAt = datetime.utcnow()
    api_key.totalCost += total_cost
    api_key.requestCount += 1

    # Deduct from user balance
    user.usedQuota += total_cost

    # SYSTEM key（Agent 内部使用）或 claude 模型 → 先扣订阅额度，再扣 credits
    # CUSTOM key + 非 claude 模型（外部 API 调用）→ 只扣 credits
    is_claude_model = model_id and model_id.lower().startswith("claude")
    if api_key.type == ApiKeyType.SYSTEM or is_claude_model:
        remaining = deduct_from_subscriptions(db, user.id, total_cost)
        if remaining > Decimal("0"):
            user.credits = max(Decimal("0"), user.credits - remaining)
        # 订阅扣费后失效缓存，下次 check_user_quota 会重新查询
        invalidate_subscription_cache(user.id)
    else:
        user.credits = max(Decimal("0"), user.credits - total_cost)

    db.commit()
    db.refresh(usage_log)

    # 更新认证缓存中的 credits（保持下次配额检查准确）
    if cache_key:
        update_cached_credits(cache_key, user.credits)

    logger.debug(
        f"[ApiKey] Usage recorded | key_id={api_key.id} | user_id={user.id} | "
        f"endpoint={endpoint} | tokens={input_tokens}+{output_tokens} | cost={total_cost}"
    )

    return usage_log


def get_user_api_keys(
    db: Session,
    user: User,
    include_system: bool = False,
) -> list[ApiKey]:
    """
    Get all API keys for a user.

    Args:
        db: Database session
        user: User to get keys for
        include_system: Whether to include SYSTEM type keys

    Returns:
        List of ApiKey instances
    """
    query = db.query(ApiKey).filter(ApiKey.userId == user.id)

    if not include_system:
        query = query.filter(ApiKey.type == ApiKeyType.CUSTOM)

    return query.order_by(ApiKey.createdAt.desc()).all()


def get_api_key_by_id(db: Session, key_id: str, user: User) -> Optional[ApiKey]:
    """
    Get an API key by ID, ensuring it belongs to the user.

    Args:
        db: Database session
        key_id: API key ID
        user: User who should own the key

    Returns:
        ApiKey if found and owned by user, None otherwise
    """
    return (
        db.query(ApiKey)
        .filter(
            ApiKey.id == key_id,
            ApiKey.userId == user.id,
        )
        .first()
    )


def update_api_key(
    db: Session,
    api_key: ApiKey,
    name: Optional[str] = None,
    description: Optional[str] = None,
    status: Optional[ApiKeyStatus] = None,
) -> ApiKey:
    """
    Update an API key.

    Args:
        db: Database session
        api_key: API key to update
        name: New name (optional)
        description: New description (optional)
        status: New status (optional)

    Returns:
        Updated ApiKey instance
    """
    if name is not None:
        api_key.name = name
    if description is not None:
        api_key.description = description
    if status is not None:
        api_key.status = status

    db.commit()
    db.refresh(api_key)

    logger.info(f"[ApiKey] Updated key | key_id={api_key.id}")

    return api_key


def delete_api_key(db: Session, api_key: ApiKey) -> None:
    """
    Delete an API key.

    Args:
        db: Database session
        api_key: API key to delete
    """
    key_id = api_key.id
    user_id = api_key.userId

    db.delete(api_key)
    db.commit()

    logger.info(f"[ApiKey] Deleted key | key_id={key_id} | user_id={user_id}")


def check_user_quota(
    user: User,
    api_key: Optional[ApiKey] = None,
    db: Optional[Session] = None,
    model_id: Optional[str] = None,
) -> bool:
    """
    Check if user has sufficient quota to make API calls.

    SYSTEM key（Agent 内部）→ 检查订阅额度 + credits
    CUSTOM key + claude 模型 → 检查订阅额度 + credits
    CUSTOM key + 其他模型 / 无 key → 只检查 credits

    订阅额度结果缓存 60 秒，避免 Agent 模式下每次请求都查数据库。
    """
    is_system_key = api_key and api_key.type == ApiKeyType.SYSTEM
    is_claude_model = model_id and model_id.lower().startswith("claude")
    can_use_subscription = is_system_key or is_claude_model

    if can_use_subscription and db:
        from app.core.auth_cache import (
            get_cached_subscription_remaining,
            set_subscription_remaining_cache,
        )

        # 先查缓存
        sub_remaining = get_cached_subscription_remaining(user.id)
        if sub_remaining is None:
            # 缓存未命中 → 查数据库并缓存
            from app.services.subscription import get_subscription_remaining

            sub_remaining = get_subscription_remaining(db, user.id)
            set_subscription_remaining_cache(user.id, sub_remaining)

        if sub_remaining > Decimal("0"):
            return True

    return user.credits > Decimal("0")
