# backend/app/routers/pinned_folders.py
from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import get_current_active_user
from app.models.conversation import Conversation
from app.models.pinned_folder import PinnedFolder
from app.models.user import User
from app.schemas.pinned_folder import (
    PinnedFolderCreate,
    PinnedFolderResponse,
    PinnedFolderUpdate,
)

router = APIRouter()


@router.get("", response_model=List[PinnedFolderResponse])
async def list_pinned_folders(
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """获取用户所有置顶文件夹"""
    folders = (
        db.query(PinnedFolder)
        .filter(PinnedFolder.userId == current_user.id)
        .order_by(PinnedFolder.createdAt.asc())
        .all()
    )

    # 为每个文件夹加载对话（按 updatedAt 排序）
    result = []
    for folder in folders:
        conversations = (
            db.query(Conversation)
            .filter(
                Conversation.folderId == folder.id,
                Conversation.isPinned == True,
            )
            .order_by(Conversation.updatedAt.desc())
            .all()
        )
        folder_response = PinnedFolderResponse.model_validate(folder)
        folder_response.conversations = [
            {"id": c.id, "title": c.title, "updatedAt": c.updatedAt} for c in conversations
        ]
        result.append(folder_response)

    return result


@router.post("", response_model=PinnedFolderResponse, status_code=status.HTTP_201_CREATED)
async def create_pinned_folder(
    request: PinnedFolderCreate,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """创建置顶文件夹"""
    folder = PinnedFolder(
        name=request.name,
        userId=current_user.id,
    )
    db.add(folder)
    db.commit()
    db.refresh(folder)

    return PinnedFolderResponse.model_validate(folder)


@router.patch("/{folder_id}", response_model=PinnedFolderResponse)
async def update_pinned_folder(
    folder_id: str,
    request: PinnedFolderUpdate,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """更新置顶文件夹（重命名）"""
    folder = (
        db.query(PinnedFolder)
        .filter(PinnedFolder.id == folder_id, PinnedFolder.userId == current_user.id)
        .first()
    )

    if not folder:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Folder not found")

    if request.name is not None:
        folder.name = request.name

    db.commit()
    db.refresh(folder)

    return PinnedFolderResponse.model_validate(folder)


@router.delete("/{folder_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_pinned_folder(
    folder_id: str,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """删除置顶文件夹（对话移到顶层）"""
    folder = (
        db.query(PinnedFolder)
        .filter(PinnedFolder.id == folder_id, PinnedFolder.userId == current_user.id)
        .first()
    )

    if not folder:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Folder not found")

    # 将文件夹内的对话移到顶层（folderId 设为 None）
    db.query(Conversation).filter(Conversation.folderId == folder_id).update({"folderId": None})

    db.delete(folder)
    db.commit()
