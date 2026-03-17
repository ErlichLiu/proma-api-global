"""
Admin Multimodal Models API

Admin endpoints for managing multimodal models (CRUD operations).
"""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_async_db
from app.dependencies import get_admin_user
from app.models import MultimodalModel, User
from app.models.enums import MultimodalModelType
from app.schemas.multimodal_model import (
    MultimodalModelCreate,
    MultimodalModelListResponse,
    MultimodalModelResponse,
    MultimodalModelUpdate,
)
from app.services.multimodal_pricing import invalidate_price_cache

router = APIRouter(tags=["admin-multimodal-models"])


@router.get("", response_model=MultimodalModelListResponse)
async def list_multimodal_models(
    type: Optional[MultimodalModelType] = Query(None, description="Filter by model type"),
    include_inactive: bool = Query(False, description="Include inactive models"),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_async_db),
    current_user: User = Depends(get_admin_user),
):
    """
    List all multimodal models (admin view includes inactive).
    """
    query = select(MultimodalModel)

    if type:
        query = query.where(MultimodalModel.type == type)

    if not include_inactive:
        query = query.where(MultimodalModel.isActive == True)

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
    current_user: User = Depends(get_admin_user),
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


@router.post("", response_model=MultimodalModelResponse, status_code=status.HTTP_201_CREATED)
async def create_multimodal_model(
    data: MultimodalModelCreate,
    db: AsyncSession = Depends(get_async_db),
    current_user: User = Depends(get_admin_user),
):
    """
    Create a new multimodal model.
    """
    # Check if model ID already exists
    existing = await db.execute(select(MultimodalModel).where(MultimodalModel.id == data.id))
    if existing.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Model with ID {data.id} already exists",
        )

    model = MultimodalModel(
        id=data.id,
        name=data.name,
        icon=data.icon,
        type=data.type,
        providerId=data.providerId,
        billingUnit=data.billingUnit,
        pricePerUnit=data.pricePerUnit,
        inputPricePer1M=data.inputPricePer1M,
        outputPricePer1M=data.outputPricePer1M,
        isPublic=data.isPublic,
        isActive=data.isActive,
        sortOrder=data.sortOrder,
        model_metadata=data.model_metadata,
    )

    db.add(model)
    await db.commit()
    await db.refresh(model)

    return MultimodalModelResponse.model_validate(model)


@router.patch("/{model_id}", response_model=MultimodalModelResponse)
async def update_multimodal_model(
    model_id: str,
    data: MultimodalModelUpdate,
    db: AsyncSession = Depends(get_async_db),
    current_user: User = Depends(get_admin_user),
):
    """
    Update a multimodal model.
    """
    result = await db.execute(select(MultimodalModel).where(MultimodalModel.id == model_id))
    model = result.scalar_one_or_none()

    if not model:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Multimodal model {model_id} not found",
        )

    # Update fields
    update_data = data.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(model, field, value)

    await db.commit()
    await db.refresh(model)

    # Invalidate price cache for this model
    invalidate_price_cache(model_id)

    return MultimodalModelResponse.model_validate(model)


@router.delete("/{model_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_multimodal_model(
    model_id: str,
    db: AsyncSession = Depends(get_async_db),
    current_user: User = Depends(get_admin_user),
):
    """
    Delete a multimodal model.
    """
    result = await db.execute(select(MultimodalModel).where(MultimodalModel.id == model_id))
    model = result.scalar_one_or_none()

    if not model:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Multimodal model {model_id} not found",
        )

    await db.delete(model)
    await db.commit()

    # Invalidate price cache for this model
    invalidate_price_cache(model_id)

    return None
