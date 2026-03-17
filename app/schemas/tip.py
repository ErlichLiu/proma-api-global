from enum import Enum

from pydantic import BaseModel


class TipPlatform(str, Enum):
    ALL = "all"
    MACOS = "macos"
    WINDOWS = "windows"


class TipResponse(BaseModel):
    id: int
    content: str
    platform: TipPlatform

    class Config:
        from_attributes = True


class TipsListResponse(BaseModel):
    tips: list[TipResponse]
