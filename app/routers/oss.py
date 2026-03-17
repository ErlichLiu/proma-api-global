import time

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.dependencies import get_current_active_user
from app.models.user import User
from app.services.oss import generate_download_url, generate_oss_path, generate_upload_url

router = APIRouter()


class SignRequest(BaseModel):
    filename: str
    contentType: str
    prefix: str = "chat-images"  # 默认前缀，可以传 "avatars" 等


class SignResponse(BaseModel):
    uploadUrl: str
    ossPath: str


class DownloadSignRequest(BaseModel):
    path: str
    expires: int = 3600  # 默认 1 小时


class DownloadSignResponse(BaseModel):
    url: str
    expiresAt: int


@router.post("/sign", response_model=SignResponse)
async def get_signed_url(
    request: SignRequest, current_user: User = Depends(get_current_active_user)
):
    """Generate signed URL for uploading image to OSS"""
    # Generate path with custom prefix
    path = generate_oss_path(request.filename, prefix=request.prefix)

    # Generate signed URLs
    result = generate_upload_url(path, content_type=request.contentType)

    return SignResponse(**result)


@router.post("/sign/download", response_model=DownloadSignResponse)
async def get_download_signed_url(
    request: DownloadSignRequest, current_user: User = Depends(get_current_active_user)
):
    """Generate signed URL for downloading file from OSS"""
    url = generate_download_url(request.path, expires=request.expires)
    expires_at = int(time.time()) + request.expires

    return DownloadSignResponse(url=url, expiresAt=expires_at)
