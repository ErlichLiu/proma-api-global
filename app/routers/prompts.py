from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import get_current_active_user
from app.models.prompt import Prompt
from app.models.user import User
from app.schemas.prompt import PromptCreate, PromptResponse, PromptUpdate

router = APIRouter()


class PromptsListResponse(BaseModel):
    publicPrompts: List[PromptResponse]
    privatePrompts: List[PromptResponse]
    globalDefault: Optional[PromptResponse] = None
    userDefault: Optional[PromptResponse] = None
    userDefaultPromptId: Optional[str] = None


@router.get("", response_model=PromptsListResponse)
async def list_prompts(
    current_user: User = Depends(get_current_active_user), db: Session = Depends(get_db)
):
    """List prompts - public prompts and user's private prompts"""
    # Get all active prompts (public or user's own)
    prompts = (
        db.query(Prompt)
        .filter(
            Prompt.isActive == True,
            or_(
                Prompt.userId == None,  # Public prompts
                Prompt.userId == current_user.id,  # User's private prompts
            ),
        )
        .order_by(Prompt.sortOrder, Prompt.createdAt.desc())
        .all()
    )

    public_prompts = []
    private_prompts = []
    global_default = None
    user_default = None

    for p in prompts:
        prompt_response = PromptResponse.model_validate(p)
        if p.userId is None:
            # Public prompt
            public_prompts.append(prompt_response)
            if p.isDefault:
                global_default = prompt_response
        else:
            # Private prompt
            private_prompts.append(prompt_response)

        # Check if this is the user's default prompt
        if current_user.defaultPromptId and p.id == current_user.defaultPromptId:
            user_default = prompt_response

    return PromptsListResponse(
        publicPrompts=public_prompts,
        privatePrompts=private_prompts,
        globalDefault=global_default,
        userDefault=user_default,
        userDefaultPromptId=current_user.defaultPromptId,
    )


@router.post("", response_model=PromptResponse, status_code=status.HTTP_201_CREATED)
async def create_prompt(
    request: PromptCreate,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """Create a new prompt (always private for regular users)"""
    prompt = Prompt(
        name=request.name,
        content=request.content,
        description=request.description,
        userId=current_user.id,  # Private prompt owned by user
    )
    db.add(prompt)
    db.commit()
    db.refresh(prompt)

    return PromptResponse.model_validate(prompt)


@router.get("/{prompt_id}", response_model=PromptResponse)
async def get_prompt(
    prompt_id: str,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """Get a specific prompt"""
    prompt = db.query(Prompt).filter(Prompt.id == prompt_id).first()

    if not prompt:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Prompt not found")

    # Check access: public prompts or user's own prompts
    if prompt.userId is not None and prompt.userId != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")

    return PromptResponse.model_validate(prompt)


@router.patch("/{prompt_id}", response_model=PromptResponse)
async def update_prompt(
    prompt_id: str,
    request: PromptUpdate,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """Update a prompt (users can only update their own prompts)"""
    prompt = (
        db.query(Prompt).filter(Prompt.id == prompt_id, Prompt.userId == current_user.id).first()
    )

    if not prompt:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Prompt not found or access denied"
        )

    update_data = request.model_dump(exclude_unset=True)
    # Users cannot change isDefault for public prompts (admin only)
    if prompt.userId is not None:
        update_data.pop("isDefault", None)

    for key, value in update_data.items():
        setattr(prompt, key, value)

    db.commit()
    db.refresh(prompt)

    return PromptResponse.model_validate(prompt)


@router.delete("/{prompt_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_prompt(
    prompt_id: str,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """Delete a prompt (users can only delete their own prompts)"""
    prompt = (
        db.query(Prompt).filter(Prompt.id == prompt_id, Prompt.userId == current_user.id).first()
    )

    if not prompt:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Prompt not found or access denied"
        )

    db.delete(prompt)
    db.commit()


@router.post("/{prompt_id}/set-default")
async def set_default_prompt(
    prompt_id: str,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """Set a prompt as user's default"""
    prompt = db.query(Prompt).filter(Prompt.id == prompt_id).first()

    if not prompt:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Prompt not found")

    # Check access: public prompts or user's own prompts
    if prompt.userId is not None and prompt.userId != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")

    current_user.defaultPromptId = prompt_id
    db.commit()

    return {"message": "Default prompt set"}


@router.delete("/{prompt_id}/set-default", status_code=status.HTTP_204_NO_CONTENT)
async def clear_default_prompt(
    prompt_id: str,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """Clear user's default prompt"""
    # Only clear if the current default matches this prompt
    if current_user.defaultPromptId == prompt_id:
        current_user.defaultPromptId = None
        db.commit()
