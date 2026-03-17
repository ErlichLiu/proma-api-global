"""
API Key 认证缓存。

Agent 模式下同一 session 内使用相同 API Key，
缓存认证结果和订阅额度，避免每次请求都查询数据库。
"""

import time
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Dict, Optional

from app.core.logger import logger
from app.models.enums import ApiKeyStatus, ApiKeyType, UserStatus

# ---------------------------------------------------------------------------
# 认证缓存（30 分钟 TTL）
# ---------------------------------------------------------------------------
_AUTH_CACHE_TTL = 30 * 60  # 30 分钟


@dataclass
class CachedAuthEntry:
    """缓存的认证数据快照"""

    api_key_id: str
    api_key_key: str  # pk_xxxxx 原始字符串
    api_key_type: ApiKeyType
    api_key_status: ApiKeyStatus
    api_key_expires_at: Optional[datetime]
    user_id: str
    user_status: UserStatus
    user_credits: Decimal
    cached_at: float = field(default_factory=time.time)


_auth_cache: Dict[str, CachedAuthEntry] = {}


def get_cached_auth(key: str) -> Optional[CachedAuthEntry]:
    """查找有效的缓存认证条目。命中返回 entry，过期/无效返回 None。"""
    entry = _auth_cache.get(key)
    if entry is None:
        return None

    # TTL 检查
    if time.time() - entry.cached_at >= _AUTH_CACHE_TTL:
        del _auth_cache[key]
        return None

    # 状态检查
    if entry.api_key_status != ApiKeyStatus.ACTIVE:
        del _auth_cache[key]
        return None

    # 过期检查
    if entry.api_key_expires_at and entry.api_key_expires_at < datetime.utcnow():
        del _auth_cache[key]
        return None

    return entry


def set_auth_cache(key: str, entry: CachedAuthEntry) -> None:
    """写入认证缓存。"""
    _auth_cache[key] = entry
    logger.debug(f"[AuthCache] Set | key_id={entry.api_key_id} | user_id={entry.user_id}")


def update_cached_credits(key: str, new_credits: Decimal) -> None:
    """在 usage recording 后更新缓存中的 credits，保持下次配额检查准确。"""
    entry = _auth_cache.get(key)
    if entry:
        entry.user_credits = new_credits


def invalidate_auth_cache(key: str) -> None:
    """手动失效某个 key 的缓存（key 被删除/禁用时调用）。"""
    _auth_cache.pop(key, None)


def invalidate_auth_cache_by_user(user_id: str) -> None:
    """失效指定用户所有 API Key 的认证缓存（充值后调用，确保下次请求使用最新 credits）。"""
    keys_to_delete = [k for k, v in _auth_cache.items() if v.user_id == user_id]
    for k in keys_to_delete:
        del _auth_cache[k]
    if keys_to_delete:
        logger.debug(f"[AuthCache] 已清除用户 {user_id} 的 {len(keys_to_delete)} 条认证缓存")


# ---------------------------------------------------------------------------
# 订阅额度缓存（60 秒 TTL）
# ---------------------------------------------------------------------------
_QUOTA_CACHE_TTL = 60  # 60 秒


@dataclass
class _CachedQuota:
    remaining: Decimal
    cached_at: float


_quota_cache: Dict[str, _CachedQuota] = {}


def get_cached_subscription_remaining(user_id: str) -> Optional[Decimal]:
    """查询缓存的订阅剩余额度。"""
    cached = _quota_cache.get(user_id)
    if cached and time.time() - cached.cached_at < _QUOTA_CACHE_TTL:
        return cached.remaining
    if cached:
        del _quota_cache[user_id]
    return None


def set_subscription_remaining_cache(user_id: str, remaining: Decimal) -> None:
    _quota_cache[user_id] = _CachedQuota(remaining, time.time())


def invalidate_subscription_cache(user_id: str) -> None:
    """在订阅扣费后失效缓存。"""
    _quota_cache.pop(user_id, None)


# ---------------------------------------------------------------------------
# 代理对象 — 提供只读属性访问，避免 auth 路径的数据库查询
# record_api_key_usage 会检测代理类型并从 DB 重新加载真实对象
# ---------------------------------------------------------------------------


class CachedApiKeyProxy:
    """
    API Key 缓存代理。
    对外暴露与 ApiKey 模型相同的只读属性，用于认证和配额检查。
    """

    __slots__ = ("id", "type", "status", "expiresAt", "userId", "_cache_key")

    def __init__(self, entry: CachedAuthEntry):
        self.id = entry.api_key_id
        self.type = entry.api_key_type
        self.status = entry.api_key_status
        self.expiresAt = entry.api_key_expires_at
        self.userId = entry.user_id
        self._cache_key = entry.api_key_key  # 用于在 recording 后更新缓存


class CachedUserProxy:
    """
    User 缓存代理。
    对外暴露与 User 模型相同的只读属性，用于认证和配额检查。
    """

    __slots__ = ("id", "status", "credits")

    def __init__(self, entry: CachedAuthEntry):
        self.id = entry.user_id
        self.status = entry.user_status
        self.credits = entry.user_credits
