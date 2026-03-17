from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import get_current_active_user
from app.models.enums import ApiKeyType
from app.models.user import User
from app.schemas.api_key import (
    ApiKeyCreate,
    ApiKeyCreateResponse,
    ApiKeyResponse,
    ApiKeyUpdate,
    SystemApiKeyResponse,
)
from app.services.api_key import (
    create_api_key,
    delete_api_key,
    get_api_key_by_id,
    get_or_create_system_key,
    get_user_api_keys,
    update_api_key,
)

router = APIRouter()


@router.get("/system", response_model=SystemApiKeyResponse)
async def get_system_api_key(
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """
    Get or create a system API key for the current user.
    Used by Electron app to get the internal API key.
    This endpoint returns the full key (unlike custom keys).
    """
    api_key = get_or_create_system_key(db, current_user)
    return api_key


@router.get("", response_model=List[ApiKeyResponse])
async def list_api_keys(
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """
    List all custom API keys for the current user.
    System keys are not included in this list.
    """
    return get_user_api_keys(db, current_user, include_system=False)


@router.post("", response_model=ApiKeyCreateResponse, status_code=status.HTTP_201_CREATED)
async def create_custom_api_key(
    data: ApiKeyCreate,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """
    Create a new custom API key.
    The full key is only returned once on creation.
    """
    api_key = create_api_key(
        db=db,
        user=current_user,
        name=data.name,
        key_type=ApiKeyType.CUSTOM,
        description=data.description,
        expires_at=data.expiresAt,
    )
    return api_key


@router.get("/{key_id}", response_model=ApiKeyResponse)
async def get_api_key(
    key_id: str,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """
    Get details of a specific API key.
    Only custom keys owned by the user can be retrieved.
    """
    api_key = get_api_key_by_id(db, key_id, current_user)

    if not api_key:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="API key not found",
        )

    # Don't allow viewing system keys through this endpoint
    if api_key.type == ApiKeyType.SYSTEM:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="API key not found",
        )

    return api_key


@router.patch("/{key_id}", response_model=ApiKeyResponse)
async def update_custom_api_key(
    key_id: str,
    data: ApiKeyUpdate,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """
    Update a custom API key.
    Only custom keys can be updated.
    """
    api_key = get_api_key_by_id(db, key_id, current_user)

    if not api_key:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="API key not found",
        )

    # Don't allow updating system keys
    if api_key.type == ApiKeyType.SYSTEM:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cannot update system API keys",
        )

    return update_api_key(
        db=db,
        api_key=api_key,
        name=data.name,
        description=data.description,
        status=data.status,
    )


@router.delete("/{key_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_custom_api_key(
    key_id: str,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """
    Delete a custom API key.
    Only custom keys can be deleted.
    """
    api_key = get_api_key_by_id(db, key_id, current_user)

    if not api_key:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="API key not found",
        )

    # Don't allow deleting system keys
    if api_key.type == ApiKeyType.SYSTEM:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cannot delete system API keys",
        )

    delete_api_key(db, api_key)
