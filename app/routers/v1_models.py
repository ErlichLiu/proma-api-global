"""
OpenAI and Anthropic compatible Models API endpoints.

This module provides /v1/models endpoint that returns model listings
in OpenAI-compatible format, allowing easy integration with various
software that supports OpenAI API format.
"""

import time
from typing import List, Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.model import Model, Provider

router = APIRouter()


# ============================================================================
# OpenAI-compatible Models Response Schemas
# ============================================================================


class OpenAIModelResponse(BaseModel):
    """OpenAI API compatible model object."""

    id: str
    object: str = "model"
    created: int
    owned_by: str


class OpenAIModelsListResponse(BaseModel):
    """OpenAI API compatible models list response."""

    object: str = "list"
    data: List[OpenAIModelResponse]


# ============================================================================
# Anthropic-compatible Models Response Schemas
# ============================================================================


class AnthropicModelResponse(BaseModel):
    """Anthropic API compatible model object."""

    type: str = "model"
    id: str
    display_name: str
    created_at: Optional[str] = None


class AnthropicModelsListResponse(BaseModel):
    """Anthropic API compatible models list response."""

    data: List[AnthropicModelResponse]
    has_more: bool = False
    first_id: Optional[str] = None
    last_id: Optional[str] = None


# ============================================================================
# Endpoints
# ============================================================================


@router.get("", response_model=OpenAIModelsListResponse)
async def list_models_openai(db: Session = Depends(get_db)):
    """
    List all available models in OpenAI-compatible format.

    This endpoint is compatible with OpenAI SDK and other clients.
    No authentication required for listing public models.

    Returns models grouped by provider in OpenAI format.
    """
    # Get all active and public models
    models = (
        db.query(Model)
        .join(Provider)
        .filter(
            Model.isActive == True,
            Model.isPublic == True,
            Provider.isActive == True,
        )
        .order_by(Provider.sortOrder, Model.sortOrder)
        .all()
    )

    # Current timestamp for created field
    current_time = int(time.time())

    # Convert to OpenAI format
    data = []
    for model in models:
        data.append(
            OpenAIModelResponse(
                id=model.id,
                object="model",
                created=current_time,
                owned_by=model.providerId,
            )
        )

    return OpenAIModelsListResponse(
        object="list",
        data=data,
    )


@router.get("/{model_id}", response_model=OpenAIModelResponse)
async def get_model_openai(model_id: str, db: Session = Depends(get_db)):
    """
    Retrieve a specific model by ID in OpenAI-compatible format.
    """
    model = (
        db.query(Model)
        .join(Provider)
        .filter(
            Model.id == model_id,
            Model.isActive == True,
            Model.isPublic == True,
            Provider.isActive == True,
        )
        .first()
    )

    if not model:
        # Return a default response even if model not found
        # This is to be compatible with OpenAI API behavior
        return OpenAIModelResponse(
            id=model_id,
            object="model",
            created=int(time.time()),
            owned_by="unknown",
        )

    return OpenAIModelResponse(
        id=model.id,
        object="model",
        created=int(time.time()),
        owned_by=model.providerId,
    )


# ============================================================================
# Anthropic-compatible endpoint (mounted at different path)
# ============================================================================


anthropic_router = APIRouter()


@anthropic_router.get("", response_model=AnthropicModelsListResponse)
async def list_models_anthropic(db: Session = Depends(get_db)):
    """
    List all available models in Anthropic-compatible format.

    This endpoint is compatible with Anthropic SDK and other clients.
    No authentication required for listing public models.
    """
    # Get all active and public models
    models = (
        db.query(Model)
        .join(Provider)
        .filter(
            Model.isActive == True,
            Model.isPublic == True,
            Provider.isActive == True,
        )
        .order_by(Provider.sortOrder, Model.sortOrder)
        .all()
    )

    # Convert to Anthropic format
    data = []
    for model in models:
        data.append(
            AnthropicModelResponse(
                type="model",
                id=model.id,
                display_name=model.name,
                created_at=model.createdAt.isoformat() if model.createdAt else None,
            )
        )

    first_id = data[0].id if data else None
    last_id = data[-1].id if data else None

    return AnthropicModelsListResponse(
        data=data,
        has_more=False,
        first_id=first_id,
        last_id=last_id,
    )


@anthropic_router.get("/{model_id}", response_model=AnthropicModelResponse)
async def get_model_anthropic(model_id: str, db: Session = Depends(get_db)):
    """
    Retrieve a specific model by ID in Anthropic-compatible format.
    """
    model = (
        db.query(Model)
        .join(Provider)
        .filter(
            Model.id == model_id,
            Model.isActive == True,
            Model.isPublic == True,
            Provider.isActive == True,
        )
        .first()
    )

    if not model:
        return AnthropicModelResponse(
            type="model",
            id=model_id,
            display_name=model_id,
        )

    return AnthropicModelResponse(
        type="model",
        id=model.id,
        display_name=model.name,
        created_at=model.createdAt.isoformat() if model.createdAt else None,
    )
