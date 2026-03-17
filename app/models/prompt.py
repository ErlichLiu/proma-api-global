from datetime import datetime
from typing import TYPE_CHECKING, Optional

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.utils.cuid import generate_cuid

if TYPE_CHECKING:
    from app.models.user import User


class Prompt(Base):
    __tablename__ = "Prompt"

    id: Mapped[str] = mapped_column(String(30), primary_key=True, default=generate_cuid)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Owner: null = public prompt (admin managed), set = private (user owned)
    userId: Mapped[Optional[str]] = mapped_column(
        String(30), ForeignKey("User.id", ondelete="CASCADE"), nullable=True, index=True
    )

    # Is this the default prompt
    isDefault: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # Sort and status
    sortOrder: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    isActive: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    createdAt: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    updatedAt: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )

    # Relationships
    user: Mapped[Optional["User"]] = relationship(
        "User", back_populates="prompts", foreign_keys=[userId]
    )
