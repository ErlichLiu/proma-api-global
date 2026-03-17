# backend/app/schemas/pinned_folder.py
from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel


class PinnedFolderCreate(BaseModel):
    name: str


class PinnedFolderUpdate(BaseModel):
    name: Optional[str] = None


class PinnedFolderConversation(BaseModel):
    """文件夹内的对话（简化版）"""

    id: str
    title: str
    updatedAt: datetime

    class Config:
        from_attributes = True


class PinnedFolderResponse(BaseModel):
    id: str
    name: str
    conversations: List[PinnedFolderConversation] = []
    createdAt: datetime
    updatedAt: datetime

    class Config:
        from_attributes = True
