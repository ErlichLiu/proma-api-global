import re
from datetime import datetime
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.models.enums import BillingMode, Role, UserStatus

# 密码验证正则：8-20位，必须包含大小写字母和数字
PASSWORD_PATTERN = re.compile(r"^(?=.*[a-z])(?=.*[A-Z])(?=.*\d).{8,20}$")
PASSWORD_ERROR_MSG = "密码必须为8-20位，包含大小写字母和数字"


def validate_password(password: str) -> str:
    if not PASSWORD_PATTERN.match(password):
        raise ValueError(PASSWORD_ERROR_MSG)
    return password


class LoginRequest(BaseModel):
    email: EmailStr
    password: str  # 登录时不验证格式，只验证密码是否正确


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=8, max_length=20)
    name: Optional[str] = None

    @field_validator("password")
    @classmethod
    def check_password(cls, v: str) -> str:
        return validate_password(v)


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: Optional[str] = None  # Refresh token for silent token refresh
    token_type: str = "bearer"
    user: "UserInToken"
    requires_verification: bool = False


class RefreshTokenRequest(BaseModel):
    """Request to refresh access token using refresh token"""

    refresh_token: str


class RefreshTokenResponse(BaseModel):
    """Response for token refresh"""

    access_token: str
    refresh_token: Optional[str] = None  # New refresh token (token rotation)


class UserInToken(BaseModel):
    id: str
    email: str
    name: Optional[str] = None
    image: Optional[str] = None
    role: Role
    status: UserStatus
    billingMode: BillingMode
    credits: Decimal
    monthlyQuota: Decimal
    usedQuotaMonthly: Decimal
    usedQuota: Decimal
    createdAt: datetime
    updatedAt: datetime
    lastLoginAt: Optional[datetime] = None

    class Config:
        from_attributes = True


class VerifyEmailRequest(BaseModel):
    email: EmailStr
    code: str = Field(..., min_length=6, max_length=6)


class ResendCodeRequest(BaseModel):
    email: EmailStr


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    email: EmailStr
    code: str = Field(..., min_length=6, max_length=6)
    password: str = Field(..., min_length=8, max_length=20)

    @field_validator("password")
    @classmethod
    def check_password(cls, v: str) -> str:
        return validate_password(v)


class WelcomeBonusResponse(BaseModel):
    """新手奖励配置响应"""

    enabled: bool
    amount: str  # Decimal as string for JSON serialization
    currency: str
    messages: dict[str, str]
    descriptions: dict[str, str]


# Rebuild TokenResponse to include UserInToken
TokenResponse.model_rebuild()
