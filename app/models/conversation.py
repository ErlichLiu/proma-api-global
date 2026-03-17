from datetime import datetime
from typing import TYPE_CHECKING, List, Optional

from sqlalchemy import JSON, DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.utils.cuid import generate_cuid

if TYPE_CHECKING:
    from app.models.message import Message
    from app.models.pinned_folder import PinnedFolder
    from app.models.prompt import Prompt
    from app.models.user import User


class Conversation(Base):
    __tablename__ = "Conversation"

    id: Mapped[str] = mapped_column(String(30), primary_key=True, default=generate_cuid)
    title: Mapped[str] = mapped_column(String(255), default="默认对话", nullable=False)
    userId: Mapped[str] = mapped_column(
        String(30), ForeignKey("User.id", ondelete="CASCADE"), nullable=False, index=True
    )
    modelId: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    systemMessage: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # 关联的提示词 ID（用于追溯 systemMessage 的来源）
    promptId: Mapped[Optional[str]] = mapped_column(
        String(30), ForeignKey("Prompt.id", ondelete="SET NULL"), nullable=True, index=True
    )
    # 上下文分隔线位置（存储 messageId 数组，表示该消息之后有分隔线）
    contextDividers: Mapped[Optional[List[str]]] = mapped_column(JSON, nullable=True, default=None)

    # 置顶相关字段
    isPinned: Mapped[bool] = mapped_column(default=False, nullable=False, index=True)
    pinnedAt: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True, index=True)
    folderId: Mapped[Optional[str]] = mapped_column(
        String(30), ForeignKey("PinnedFolder.id", ondelete="SET NULL"), nullable=True, index=True
    )

    createdAt: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    updatedAt: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False, index=True
    )

    # Relationships
    user: Mapped["User"] = relationship("User", back_populates="conversations")
    messages: Mapped[List["Message"]] = relationship(
        "Message",
        back_populates="conversation",
        cascade="all, delete-orphan",
        order_by="Message.createdAt",
    )
    prompt: Mapped[Optional["Prompt"]] = relationship("Prompt", foreign_keys=[promptId])
    folder: Mapped[Optional["PinnedFolder"]] = relationship(
        "PinnedFolder", back_populates="conversations", foreign_keys=[folderId]
    )
