from datetime import datetime
from typing import Optional

from pydantic import BaseModel


class PromptCreate(BaseModel):
    name: str
    content: str
    description: Optional[str] = None
    isDefault: Optional[bool] = False
    sortOrder: Optional[int] = 0
    isActive: Optional[bool] = True


class PromptUpdate(BaseModel):
    name: Optional[str] = None
    content: Optional[str] = None
    description: Optional[str] = None
    isDefault: Optional[bool] = None
    sortOrder: Optional[int] = None
    isActive: Optional[bool] = None


class PromptResponse(BaseModel):
    id: str
    name: str
    content: str
    description: Optional[str] = None
    userId: Optional[str] = None
    isDefault: bool
    sortOrder: int
    isActive: bool
    createdAt: datetime
    updatedAt: datetime

    class Config:
        from_attributes = True
