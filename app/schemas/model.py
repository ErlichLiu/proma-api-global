from decimal import Decimal
from typing import Any, List, Optional

from pydantic import BaseModel, Field

from app.models.enums import ReasoningType


class ProviderResponse(BaseModel):
    id: str
    name: str
    logo: Optional[str] = None
    isActive: bool
    sortOrder: int

    class Config:
        from_attributes = True


class ModelResponse(BaseModel):
    id: str
    name: str
    icon: str
    provider: str = Field(validation_alias="providerId")
    inputPricePer1M: Decimal
    outputPricePer1M: Decimal
    supportsReasoning: bool
    reasoningType: Optional[ReasoningType] = None
    isPublic: bool
    contextWindow: Optional[int] = None
    maxInputTokens: Optional[int] = None
    maxOutputTokens: Optional[int] = None
    metadata: Optional[Any] = Field(default=None, validation_alias="model_metadata")
    isActive: bool
    sortOrder: int

    class Config:
        from_attributes = True
        populate_by_name = True


class ModelGroupResponse(BaseModel):
    provider: ProviderResponse
    models: List[ModelResponse]


class ModelCreate(BaseModel):
    id: str
    name: str
    providerId: str
    icon: str
    inputPricePer1M: Decimal = Decimal("0")
    outputPricePer1M: Decimal = Decimal("0")
    supportsReasoning: bool = False
    reasoningType: Optional[ReasoningType] = None
    isPublic: bool = True
    contextWindow: Optional[int] = None
    maxInputTokens: Optional[int] = None
    maxOutputTokens: Optional[int] = None
    metadata: Optional[Any] = None
    isActive: bool = True
    sortOrder: int = 0


class ModelUpdate(BaseModel):
    id: Optional[str] = None
    name: Optional[str] = None
    icon: Optional[str] = None
    providerId: Optional[str] = None
    inputPricePer1M: Optional[Decimal] = None
    outputPricePer1M: Optional[Decimal] = None
    supportsReasoning: Optional[bool] = None
    reasoningType: Optional[ReasoningType] = None
    isPublic: Optional[bool] = None
    contextWindow: Optional[int] = None
    maxInputTokens: Optional[int] = None
    maxOutputTokens: Optional[int] = None
    metadata: Optional[Any] = None
    isActive: Optional[bool] = None
    sortOrder: Optional[int] = None


class ProviderCreate(BaseModel):
    id: str
    name: str
    logo: Optional[str] = None
    isActive: bool = True
    sortOrder: int = 0


class ProviderUpdate(BaseModel):
    name: Optional[str] = None
    logo: Optional[str] = None
    isActive: Optional[bool] = None
    sortOrder: Optional[int] = None
