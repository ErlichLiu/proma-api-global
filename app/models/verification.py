from datetime import datetime, timedelta

from sqlalchemy import DateTime, Enum, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.enums import TokenType
from app.utils.cuid import generate_cuid


class VerificationToken(Base):
    __tablename__ = "VerificationToken"

    id: Mapped[str] = mapped_column(String(30), primary_key=True, default=generate_cuid)
    email: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    code: Mapped[str] = mapped_column(String(10), nullable=False)
    type: Mapped[TokenType] = mapped_column(
        Enum(TokenType, native_enum=False, length=20), nullable=False
    )
    expiresAt: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    attemptCount: Mapped[int] = mapped_column(Integer, default=1, nullable=False)

    createdAt: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)


class OAuthState(Base):
    """Store OAuth state for cross-process validation"""

    __tablename__ = "OAuthState"

    state: Mapped[str] = mapped_column(String(64), primary_key=True)
    redirect_url: Mapped[str] = mapped_column(Text, nullable=False)
    expiresAt: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    createdAt: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)

    @classmethod
    def create(cls, state: str, redirect_url: str, expires_minutes: int = 10) -> "OAuthState":
        """Create a new OAuth state with expiration"""
        return cls(
            state=state,
            redirect_url=redirect_url,
            expiresAt=datetime.utcnow() + timedelta(minutes=expires_minutes),
        )
