from enum import Enum
from typing import Optional

from pydantic import BaseModel


class Platform(str, Enum):
    MAC_ARM64 = "mac-arm64"
    MAC_X64 = "mac-x64"
    WIN_X64 = "win-x64"
    WEB = "web"


class PlatformInfo(BaseModel):
    """Platform information for listing available platforms"""

    platform: Platform
    version: Optional[str] = None
    available: bool = True


class VersionInfo(BaseModel):
    """Version info matching electron-updater latest.yml format"""

    version: str
    path: str
    sha512: Optional[str] = None
    releaseDate: Optional[str] = None


class PlatformListResponse(BaseModel):
    """Response for listing all platforms"""

    platforms: list[PlatformInfo]
