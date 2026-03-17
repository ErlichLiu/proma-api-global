from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, Field


class ChangelogUserInfo(BaseModel):
    name: str
    image: Optional[str] = None


class ChangelogCommentItem(BaseModel):
    id: str
    content: str
    createdAt: datetime
    user: ChangelogUserInfo

    class Config:
        from_attributes = True


class ChangelogItem(BaseModel):
    id: str
    version: Optional[str] = None
    title: str
    content: str
    publishedAt: Optional[datetime] = None
    commentCount: int = 0

    class Config:
        from_attributes = True


class ChangelogListResponse(BaseModel):
    changelogs: List[ChangelogItem]
    nextCursor: Optional[str] = None


class ChangelogCommentListResponse(BaseModel):
    comments: List[ChangelogCommentItem]
    nextCursor: Optional[str] = None


class CreateCommentRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=1000)


class CreateCommentResponse(BaseModel):
    comment: ChangelogCommentItem


# Admin schemas
class ChangelogCreate(BaseModel):
    version: Optional[str] = None
    title: str
    content: str
    isPublished: bool = False


class ChangelogUpdate(BaseModel):
    version: Optional[str] = None
    title: Optional[str] = None
    content: Optional[str] = None
    isPublished: Optional[bool] = None


class ChangelogAdminItem(BaseModel):
    id: str
    version: Optional[str] = None
    title: str
    content: str
    isPublished: bool
    publishedAt: Optional[datetime] = None
    commentCount: int = 0
    createdAt: datetime
    updatedAt: datetime

    class Config:
        from_attributes = True
