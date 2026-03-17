from typing import List

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import get_current_active_user
from app.models.model import Model, Provider
from app.schemas.model import ModelGroupResponse, ModelResponse, ProviderResponse

router = APIRouter()


@router.get("", response_model=List[ModelGroupResponse])
async def list_models(db: Session = Depends(get_db)):
    """List all active models grouped by provider (public endpoint, no auth required)"""
    # Get active providers
    providers = (
        db.query(Provider).filter(Provider.isActive == True).order_by(Provider.sortOrder).all()
    )

    result = []
    for provider in providers:
        # Get active and public models for this provider
        models = (
            db.query(Model)
            .filter(Model.providerId == provider.id, Model.isActive == True, Model.isPublic == True)
            .order_by(Model.sortOrder)
            .all()
        )

        if models:  # Only include providers with models
            result.append(
                ModelGroupResponse(
                    provider=ProviderResponse.model_validate(provider),
                    models=[ModelResponse.model_validate(m) for m in models],
                )
            )

    return result


@router.post("/refresh")
async def refresh_models_cache(_: None = Depends(get_current_active_user)):
    """Refresh models cache (placeholder - cache is in-memory in original)"""
    return {"message": "Cache refreshed"}
