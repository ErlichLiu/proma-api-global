from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel


class ConversationCreate(BaseModel):
    title: Optional[str] = "默认对话"
    modelId: Optional[str] = None
    systemMessage: Optional[str] = None
    promptId: Optional[str] = None  # 关联的提示词 ID
    contextDividers: Optional[List[str]] = None  # 上下文分隔线位置


class ConversationUpdate(BaseModel):
    title: Optional[str] = None
    modelId: Optional[str] = None
    systemMessage: Optional[str] = None
    promptId: Optional[str] = None  # 关联的提示词 ID
    contextDividers: Optional[List[str]] = None  # 上下文分隔线位置


class ConversationResponse(BaseModel):
    id: str
    title: str
    modelId: Optional[str] = None
    systemMessage: Optional[str] = None
    promptId: Optional[str] = None  # 关联的提示词 ID
    contextDividers: Optional[List[str]] = None  # 上下文分隔线位置
    isPinned: bool = False
    pinnedAt: Optional[datetime] = None
    folderId: Optional[str] = None
    createdAt: datetime
    updatedAt: datetime

    class Config:
        from_attributes = True


class ConversationListResponse(BaseModel):
    conversations: List[ConversationResponse]
    nextCursor: Optional[str] = None


# ==================== Import Schemas ====================


class ImportMessage(BaseModel):
    """导入的单条消息"""

    role: str  # "user" | "assistant"
    content: str
    reasoning: Optional[str] = None


class ConversationImportRequest(BaseModel):
    """批量导入对话请求"""

    title: str
    messages: List[ImportMessage]
    batchIndex: int
    totalBatches: int
    conversationId: Optional[str] = None  # 首次导入为空，后续批次需要传入


class ConversationImportResponse(BaseModel):
    """批量导入对话响应"""

    conversationId: str
    imported: int
    batchIndex: int


# ==================== Pinned Schemas ====================


class PinnedConversationResponse(BaseModel):
    """置顶对话响应（简化版）"""

    id: str
    title: str
    pinnedAt: datetime
    folderId: Optional[str] = None

    class Config:
        from_attributes = True


class MoveToFolderRequest(BaseModel):
    """移动到文件夹请求"""

    folderId: Optional[str] = None  # None 表示移到顶层
