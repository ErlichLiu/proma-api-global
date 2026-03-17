from datetime import datetime
from typing import TYPE_CHECKING, List, Optional

from sqlalchemy import Boolean, DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.utils.cuid import generate_cuid

if TYPE_CHECKING:
    from app.models.user import User


class Changelog(Base):
    __tablename__ = "Changelog"

    id: Mapped[str] = mapped_column(String(30), primary_key=True, default=generate_cuid)
    version: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)

    isPublished: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    publishedAt: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    createdAt: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    updatedAt: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )

    # Relationships
    comments: Mapped[List["ChangelogComment"]] = relationship(
        "ChangelogComment", back_populates="changelog", cascade="all, delete-orphan"
    )


class ChangelogComment(Base):
    __tablename__ = "ChangelogComment"

    id: Mapped[str] = mapped_column(String(30), primary_key=True, default=generate_cuid)
    changelogId: Mapped[str] = mapped_column(
        String(30), ForeignKey("Changelog.id", ondelete="CASCADE"), nullable=False, index=True
    )
    userId: Mapped[str] = mapped_column(
        String(30), ForeignKey("User.id", ondelete="CASCADE"), nullable=False, index=True
    )
    content: Mapped[str] = mapped_column(String(1000), nullable=False)

    createdAt: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, nullable=False, index=True
    )

    # Relationships
    changelog: Mapped["Changelog"] = relationship("Changelog", back_populates="comments")
    user: Mapped["User"] = relationship("User")
