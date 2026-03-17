from datetime import datetime
from typing import Any, List, Optional, Union

from pydantic import BaseModel

from app.models.enums import MessageRole


class ImageUrl(BaseModel):
    url: str


class TextContent(BaseModel):
    type: str = "text"
    text: str


class ImageContent(BaseModel):
    type: str = "image_url"
    image_url: ImageUrl


ContentPart = Union[TextContent, ImageContent]


class MessageCreate(BaseModel):
    id: Optional[str] = None  # 可选，前端传递则使用，否则后端生成
    role: MessageRole
    content: Union[str, List[ContentPart]]
    reasoning: Optional[str] = None
    model: Optional[str] = None
    attachments: Optional[Any] = None
    toolCalls: Optional[Any] = None
    inputTokens: Optional[int] = None
    outputTokens: Optional[int] = None


class MessageResponse(BaseModel):
    id: str
    conversationId: str
    role: MessageRole
    content: str
    reasoning: Optional[str] = None
    model: Optional[str] = None
    attachments: Optional[Any] = None
    toolCalls: Optional[Any] = None
    inputTokens: Optional[int] = None
    outputTokens: Optional[int] = None
    createdAt: datetime

    class Config:
        from_attributes = True
