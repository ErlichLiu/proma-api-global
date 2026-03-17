from datetime import datetime
from typing import TYPE_CHECKING, List

from sqlalchemy import DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.utils.cuid import generate_cuid

if TYPE_CHECKING:
    from app.models.conversation import Conversation
    from app.models.user import User


class PinnedFolder(Base):
    __tablename__ = "PinnedFolder"

    id: Mapped[str] = mapped_column(String(30), primary_key=True, default=generate_cuid)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    userId: Mapped[str] = mapped_column(
        String(30), ForeignKey("User.id", ondelete="CASCADE"), nullable=False, index=True
    )
    order: Mapped[int] = mapped_column(Integer, default=0)
    createdAt: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    updatedAt: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )

    # Relationships
    user: Mapped["User"] = relationship("User", back_populates="pinnedFolders")
    conversations: Mapped[List["Conversation"]] = relationship(
        "Conversation", back_populates="folder", foreign_keys="Conversation.folderId"
    )
