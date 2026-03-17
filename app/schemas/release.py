from typing import Optional

from pydantic import BaseModel


class PlatformRelease(BaseModel):
    """Release info for a specific platform"""

    version: str
    fileName: str
    fileSize: int
    downloadUrl: str
    sha512: Optional[str] = None


class ReleaseInfo(BaseModel):
    """Release info containing all platforms"""

    version: str
    releaseDate: str
    platforms: dict[str, PlatformRelease]


class LatestReleaseResponse(BaseModel):
    """Response for /releases/latest endpoint"""

    release: ReleaseInfo


class HistoryReleasesResponse(BaseModel):
    """Response for /releases/history endpoint"""

    releases: list[ReleaseInfo]
