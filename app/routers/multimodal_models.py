"""
Multimodal Models API

Public endpoints for retrieving multimodal model information.
"""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_async_db
from app.models import MultimodalModel
from app.models.enums import MultimodalModelType
from app.schemas.multimodal_model import MultimodalModelListResponse, MultimodalModelResponse

router = APIRouter(prefix="/multimodal-models", tags=["multimodal-models"])


@router.get("", response_model=MultimodalModelListResponse)
async def list_multimodal_models(
    type: Optional[MultimodalModelType] = Query(None, description="Filter by model type"),
    active_only: bool = Query(True, description="Only return active models"),
    public_only: bool = Query(True, description="Only return public models"),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_async_db),
):
    """
    List all multimodal models.

    Returns models sorted by sortOrder and name.
    """
    # Build query
    query = select(MultimodalModel)

    if type:
        query = query.where(MultimodalModel.type == type)

    if active_only:
        query = query.where(MultimodalModel.isActive == True)

    if public_only:
        query = query.where(MultimodalModel.isPublic == True)

    # Get total count
    count_query = select(func.count()).select_from(query.subquery())
    total_result = await db.execute(count_query)
    total = total_result.scalar() or 0

    # Apply pagination and ordering
    query = query.order_by(MultimodalModel.sortOrder, MultimodalModel.name)
    query = query.offset(offset).limit(limit)

    result = await db.execute(query)
    models = result.scalars().all()

    return MultimodalModelListResponse(
        models=[MultimodalModelResponse.model_validate(m) for m in models],
        total=total,
    )


@router.get("/{model_id}", response_model=MultimodalModelResponse)
async def get_multimodal_model(
    model_id: str,
    db: AsyncSession = Depends(get_async_db),
):
    """
    Get a specific multimodal model by ID.
    """
    result = await db.execute(select(MultimodalModel).where(MultimodalModel.id == model_id))
    model = result.scalar_one_or_none()

    if not model:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Multimodal model {model_id} not found",
        )

    return MultimodalModelResponse.model_validate(model)
