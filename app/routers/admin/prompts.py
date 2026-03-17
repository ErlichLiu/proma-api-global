from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import get_admin_user
from app.models.prompt import Prompt
from app.models.user import User
from app.schemas.prompt import PromptCreate, PromptResponse, PromptUpdate

router = APIRouter()


@router.get("", response_model=List[PromptResponse])
async def list_all_prompts(
    admin_user: User = Depends(get_admin_user), db: Session = Depends(get_db)
):
    """List all prompts (admin only)"""
    prompts = db.query(Prompt).order_by(Prompt.sortOrder, Prompt.createdAt.desc()).all()
    return [PromptResponse.model_validate(p) for p in prompts]


@router.post("", response_model=PromptResponse, status_code=status.HTTP_201_CREATED)
async def create_prompt(
    request: PromptCreate, admin_user: User = Depends(get_admin_user), db: Session = Depends(get_db)
):
    """Create a prompt (admin only)"""
    prompt = Prompt(
        name=request.name,
        content=request.content,
        description=request.description,
        userId=admin_user.id,
        isDefault=request.isDefault,
        sortOrder=request.sortOrder,
        isActive=request.isActive,
    )
    db.add(prompt)
    db.commit()
    db.refresh(prompt)

    return PromptResponse.model_validate(prompt)


@router.patch("/{prompt_id}", response_model=PromptResponse)
async def update_prompt(
    prompt_id: str,
    request: PromptUpdate,
    admin_user: User = Depends(get_admin_user),
    db: Session = Depends(get_db),
):
    """Update any prompt (admin only)"""
    prompt = db.query(Prompt).filter(Prompt.id == prompt_id).first()
    if not prompt:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Prompt not found")

    update_data = request.model_dump(exclude_unset=True)

    # Handle isDefault - only one can be default
    if update_data.get("isDefault") is True:
        db.query(Prompt).filter(Prompt.isDefault == True, Prompt.id != prompt_id).update(
            {"isDefault": False}
        )

    for key, value in update_data.items():
        setattr(prompt, key, value)

    db.commit()
    db.refresh(prompt)

    return PromptResponse.model_validate(prompt)


@router.delete("/{prompt_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_prompt(
    prompt_id: str, admin_user: User = Depends(get_admin_user), db: Session = Depends(get_db)
):
    """Delete any prompt (admin only)"""
    prompt = db.query(Prompt).filter(Prompt.id == prompt_id).first()
    if not prompt:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Prompt not found")

    db.delete(prompt)
    db.commit()


@router.post("/{prompt_id}/set-default")
async def set_default_prompt(
    prompt_id: str, admin_user: User = Depends(get_admin_user), db: Session = Depends(get_db)
):
    """Set a prompt as the default (admin only)"""
    prompt = db.query(Prompt).filter(Prompt.id == prompt_id).first()
    if not prompt:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Prompt not found")

    # Clear existing default
    db.query(Prompt).filter(Prompt.isDefault == True).update({"isDefault": False})

    # Set new default
    prompt.isDefault = True
    db.commit()

    return {"message": "Default prompt set"}


@router.delete("/{prompt_id}/default", status_code=status.HTTP_204_NO_CONTENT)
async def clear_default_prompt(
    prompt_id: str, admin_user: User = Depends(get_admin_user), db: Session = Depends(get_db)
):
    """Clear default from a prompt (admin only)"""
    prompt = db.query(Prompt).filter(Prompt.id == prompt_id).first()
    if not prompt:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Prompt not found")

    prompt.isDefault = False
    db.commit()
