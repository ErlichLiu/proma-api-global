from datetime import datetime
from decimal import Decimal
from typing import Any, Optional

from pydantic import BaseModel

from app.models.enums import BillingUnit, MultimodalModelType


class MultimodalModelBase(BaseModel):
    """Base schema for multimodal model"""

    name: str
    icon: Optional[str] = None
    type: MultimodalModelType
    providerId: str
    billingUnit: BillingUnit
    pricePerUnit: Optional[Decimal] = None
    inputPricePer1M: Optional[Decimal] = None
    outputPricePer1M: Optional[Decimal] = None
    isPublic: bool = True
    isActive: bool = True
    sortOrder: int = 0
    model_metadata: Optional[Any] = None


class MultimodalModelCreate(MultimodalModelBase):
    """Schema for creating multimodal model"""

    id: str


class MultimodalModelUpdate(BaseModel):
    """Schema for updating multimodal model"""

    name: Optional[str] = None
    icon: Optional[str] = None
    type: Optional[MultimodalModelType] = None
    providerId: Optional[str] = None
    billingUnit: Optional[BillingUnit] = None
    pricePerUnit: Optional[Decimal] = None
    inputPricePer1M: Optional[Decimal] = None
    outputPricePer1M: Optional[Decimal] = None
    isPublic: Optional[bool] = None
    isActive: Optional[bool] = None
    sortOrder: Optional[int] = None
    model_metadata: Optional[Any] = None


class MultimodalModelResponse(MultimodalModelBase):
    """Response schema for multimodal model"""

    id: str
    createdAt: datetime
    updatedAt: datetime

    class Config:
        from_attributes = True


class MultimodalModelListResponse(BaseModel):
    """Response schema for multimodal model list"""

    models: list[MultimodalModelResponse]
    total: int
