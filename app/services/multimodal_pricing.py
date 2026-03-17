from typing import Optional

from cachetools import TTLCache
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.multimodal_model import MultimodalModel

# 1 hour TTL cache (3600 seconds)
_price_cache: TTLCache[str, MultimodalModel] = TTLCache(maxsize=100, ttl=3600)


async def get_model_price(model_id: str, db: AsyncSession) -> Optional[MultimodalModel]:
    """
    Get multimodal model price with 1 hour memory cache.

    Args:
        model_id: The multimodal model ID
        db: Database session

    Returns:
        MultimodalModel if found, None otherwise
    """
    # Check cache first
    if model_id in _price_cache:
        return _price_cache[model_id]

    # Query from database
    result = await db.execute(select(MultimodalModel).where(MultimodalModel.id == model_id))
    model = result.scalar_one_or_none()

    if model:
        _price_cache[model_id] = model

    return model


def invalidate_price_cache(model_id: Optional[str] = None) -> None:
    """
    Clear the price cache.

    Args:
        model_id: If provided, only invalidate this model's cache.
                  If None, clear the entire cache.
    """
    if model_id:
        _price_cache.pop(model_id, None)
    else:
        _price_cache.clear()


def get_all_cached_models() -> dict[str, MultimodalModel]:
    """
    Get all currently cached models (for debugging).

    Returns:
        Dict of model_id -> MultimodalModel
    """
    return dict(_price_cache)
