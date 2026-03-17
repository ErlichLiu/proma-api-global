from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.logger import logger
from app.database import get_db
from app.dependencies import get_admin_user
from app.models.model import Model, Provider
from app.models.user import User
from app.schemas.model import ProviderCreate, ProviderResponse, ProviderUpdate

router = APIRouter()


class ModelCount(BaseModel):
    models: int


class ProviderDetailResponse(ProviderResponse):
    baseUrl: Optional[str] = None
    apiKey: Optional[str] = None  # Note: In production, mask this
    _count: Optional[ModelCount] = None

    class Config:
        from_attributes = True


class ReorderItem(BaseModel):
    id: str
    sortOrder: int


class ReorderRequest(BaseModel):
    items: List[ReorderItem]


# IMPORTANT: /reorder must be defined BEFORE /{provider_id} routes
# otherwise FastAPI will match "reorder" as a provider_id
@router.post("/reorder")
async def reorder_providers(
    request: ReorderRequest,
    admin_user: User = Depends(get_admin_user),
    db: Session = Depends(get_db),
):
    """Reorder providers (admin only)"""
    logger.info(
        f"[Admin] Reordering providers: admin={admin_user.email}, items={len(request.items)}"
    )

    for item in request.items:
        provider = db.query(Provider).filter(Provider.id == item.id).first()
        if provider:
            provider.sortOrder = item.sortOrder

    db.commit()
    return {"message": "Providers reordered"}


@router.get("", response_model=List[ProviderDetailResponse])
async def list_providers(
    all: bool = False, admin_user: User = Depends(get_admin_user), db: Session = Depends(get_db)
):
    """List all providers (admin only)"""
    query = db.query(Provider)
    if not all:
        query = query.filter(Provider.isActive == True)
    providers = query.order_by(Provider.sortOrder).all()

    # Get model counts
    model_counts = dict(
        db.query(Model.provider, func.count(Model.id)).group_by(Model.provider).all()
    )

    result = []
    for p in providers:
        data = ProviderDetailResponse.model_validate(p)
        data._count = ModelCount(models=model_counts.get(p.id, 0))
        result.append(data)

    return result


@router.post("", response_model=ProviderDetailResponse, status_code=status.HTTP_201_CREATED)
async def create_provider(
    request: ProviderCreate,
    admin_user: User = Depends(get_admin_user),
    db: Session = Depends(get_db),
):
    """Create a new provider (admin only)"""
    existing = db.query(Provider).filter(Provider.id == request.id).first()
    if existing:
        logger.warning(
            f"[Admin] Create provider failed: ID {request.id} already exists, "
            f"admin={admin_user.email}"
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Provider with this ID already exists"
        )

    provider = Provider(**request.model_dump())
    db.add(provider)
    db.commit()
    db.refresh(provider)

    logger.info(
        f"[Admin] Provider created: admin={admin_user.email}, "
        f"provider={provider.id} ({provider.name})"
    )

    return ProviderDetailResponse.model_validate(provider)


@router.get("/{provider_id}", response_model=ProviderDetailResponse)
async def get_provider(
    provider_id: str, admin_user: User = Depends(get_admin_user), db: Session = Depends(get_db)
):
    """Get a specific provider (admin only)"""
    provider = db.query(Provider).filter(Provider.id == provider_id).first()
    if not provider:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Provider not found")
    return ProviderDetailResponse.model_validate(provider)


@router.patch("/{provider_id}", response_model=ProviderDetailResponse)
async def update_provider(
    provider_id: str,
    request: ProviderUpdate,
    admin_user: User = Depends(get_admin_user),
    db: Session = Depends(get_db),
):
    """Update a provider (admin only)"""
    provider = db.query(Provider).filter(Provider.id == provider_id).first()
    if not provider:
        logger.warning(f"[Admin] Update provider failed: {provider_id} not found")
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Provider not found")

    update_data = request.model_dump(exclude_unset=True)

    # Log changes
    changes = []
    for key, value in update_data.items():
        old_value = getattr(provider, key, None)
        # Mask API key in logs
        if key == "apiKey":
            old_display = "***" if old_value else None
            new_display = "***" if value else None
            if old_display != new_display:
                changes.append(f"{key}: {old_display} → {new_display}")
        elif old_value != value:
            changes.append(f"{key}: {old_value} → {value}")
        setattr(provider, key, value)

    if changes:
        logger.info(
            f"[Admin] Provider updated: admin={admin_user.email}, "
            f"provider={provider_id}, changes=[{', '.join(changes)}]"
        )

    db.commit()
    db.refresh(provider)

    return ProviderDetailResponse.model_validate(provider)


@router.delete("/{provider_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_provider(
    provider_id: str, admin_user: User = Depends(get_admin_user), db: Session = Depends(get_db)
):
    """Delete a provider (admin only)"""
    provider = db.query(Provider).filter(Provider.id == provider_id).first()
    if not provider:
        logger.warning(f"[Admin] Delete provider failed: {provider_id} not found")
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Provider not found")

    provider_name = provider.name
    db.delete(provider)
    db.commit()

    logger.info(
        f"[Admin] Provider deleted: admin={admin_user.email}, "
        f"provider={provider_id} ({provider_name})"
    )
