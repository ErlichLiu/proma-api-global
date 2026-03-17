from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import get_admin_user
from app.models.model import Model
from app.models.user import User
from app.schemas.model import ModelCreate, ModelResponse, ModelUpdate

router = APIRouter()


# IMPORTANT: /reorder must be defined BEFORE /{model_id} routes
# otherwise FastAPI will match "reorder" as a model_id
@router.post("/reorder")
async def reorder_models(
    orders: List[dict],  # [{"id": "model-id", "sortOrder": 1}, ...]
    admin_user: User = Depends(get_admin_user),
    db: Session = Depends(get_db),
):
    """Reorder models (admin only)"""
    for order in orders:
        model = db.query(Model).filter(Model.id == order["id"]).first()
        if model:
            model.sortOrder = order["sortOrder"]

    db.commit()
    return {"message": "Models reordered"}


@router.get("", response_model=List[ModelResponse])
async def list_all_models(
    admin_user: User = Depends(get_admin_user), db: Session = Depends(get_db)
):
    """List all models including inactive ones (admin only)"""
    models = db.query(Model).order_by(Model.providerId, Model.sortOrder).all()
    return [ModelResponse.model_validate(m) for m in models]


@router.post("", response_model=ModelResponse, status_code=status.HTTP_201_CREATED)
async def create_model(
    request: ModelCreate, admin_user: User = Depends(get_admin_user), db: Session = Depends(get_db)
):
    """Create a new model (admin only)"""
    existing = db.query(Model).filter(Model.id == request.id).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Model with this ID already exists"
        )

    data = request.model_dump()
    # Rename metadata -> model_metadata (SQLAlchemy reserved name workaround)
    if "metadata" in data:
        data["model_metadata"] = data.pop("metadata")
    model = Model(**data)
    db.add(model)
    db.commit()
    db.refresh(model)

    return ModelResponse.model_validate(model)


@router.get("/{model_id}", response_model=ModelResponse)
async def get_model(
    model_id: str, admin_user: User = Depends(get_admin_user), db: Session = Depends(get_db)
):
    """Get a specific model (admin only)"""
    model = db.query(Model).filter(Model.id == model_id).first()
    if not model:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Model not found")
    return ModelResponse.model_validate(model)


@router.patch("/{model_id}", response_model=ModelResponse)
async def update_model(
    model_id: str,
    request: ModelUpdate,
    admin_user: User = Depends(get_admin_user),
    db: Session = Depends(get_db),
):
    """Update a model (admin only)"""
    model = db.query(Model).filter(Model.id == model_id).first()
    if not model:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Model not found")

    update_data = request.model_dump(exclude_unset=True)
    # Rename metadata -> model_metadata (SQLAlchemy reserved name workaround)
    if "metadata" in update_data:
        update_data["model_metadata"] = update_data.pop("metadata")
    for key, value in update_data.items():
        setattr(model, key, value)

    db.commit()
    db.refresh(model)

    return ModelResponse.model_validate(model)


@router.delete("/{model_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_model(
    model_id: str, admin_user: User = Depends(get_admin_user), db: Session = Depends(get_db)
):
    """Delete a model (admin only)"""
    model = db.query(Model).filter(Model.id == model_id).first()
    if not model:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Model not found")

    db.delete(model)
    db.commit()
