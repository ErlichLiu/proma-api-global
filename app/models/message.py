from datetime import datetime
from typing import TYPE_CHECKING, Any, Optional

from sqlalchemy import JSON, DateTime, Enum, ForeignKey, Integer, String
from sqlalchemy.dialects.mysql import MEDIUMTEXT
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.enums import MessageRole
from app.utils.cuid import generate_cuid

if TYPE_CHECKING:
    from app.models.conversation import Conversation


class Message(Base):
    __tablename__ = "Message"

    id: Mapped[str] = mapped_column(String(30), primary_key=True, default=generate_cuid)
    conversationId: Mapped[str] = mapped_column(
        String(30), ForeignKey("Conversation.id", ondelete="CASCADE"), nullable=False, index=True
    )
    role: Mapped[MessageRole] = mapped_column(
        Enum(MessageRole, native_enum=False, length=20), nullable=False
    )
    content: Mapped[str] = mapped_column(MEDIUMTEXT, nullable=False)
    reasoning: Mapped[Optional[str]] = mapped_column(MEDIUMTEXT, nullable=True)
    model: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    attachments: Mapped[Optional[Any]] = mapped_column(JSON, nullable=True)
    toolCalls: Mapped[Optional[Any]] = mapped_column(JSON, nullable=True)

    # Token counts (optional, only for assistant messages)
    inputTokens: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    outputTokens: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    createdAt: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, nullable=False, index=True
    )

    # Relationships
    conversation: Mapped["Conversation"] = relationship("Conversation", back_populates="messages")
