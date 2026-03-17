from datetime import datetime
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel

from app.models.enums import SpeechUsageStatus


class SpeechRecognitionResult(BaseModel):
    """Real-time speech recognition result"""

    text: str
    is_final: bool = False
    utterance_id: str = ""


class SpeechUsageLogResponse(BaseModel):
    """Speech usage log response"""

    id: str
    userId: str
    modelId: Optional[str]
    modelName: str
    durationSeconds: float
    cost: Decimal
    status: SpeechUsageStatus
    errorMessage: Optional[str]
    createdAt: datetime

    class Config:
        from_attributes = True


class SpeechRecognitionError(BaseModel):
    """Error response for speech recognition"""

    code: str
    message: str
