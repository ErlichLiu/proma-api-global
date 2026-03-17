import asyncio
import re

from fastapi import APIRouter, HTTPException
from fastapi.responses import PlainTextResponse, RedirectResponse

from app.core.logger import logger
from app.schemas.update import Platform, PlatformInfo, PlatformListResponse
from app.services.oss import (
    generate_release_download_url,
    get_release_content,
    release_exists,
)

router = APIRouter()

# OSS path prefix for releases
RELEASES_PREFIX = "releases"

# Filename validation pattern: alphanumeric, dashes, underscores, dots
SAFE_FILENAME_PATTERN = re.compile(r"^[\w\-\.]+$")


def validate_filename(filename: str) -> bool:
    """Validate filename contains only safe characters and no path traversal"""
    if not filename:
        return False
    if ".." in filename:
        return False
    if "/" in filename or "\\" in filename:
        return False
    return bool(SAFE_FILENAME_PATTERN.match(filename))


def get_oss_path(platform: Platform, filename: str | None = None) -> str:
    """Build OSS path for a platform file"""
    if filename:
        return f"{RELEASES_PREFIX}/{platform.value}/{filename}"
    return f"{RELEASES_PREFIX}/{platform.value}/"


def get_latest_yml_name(platform: Platform) -> str:
    """Get the latest.yml filename for a platform"""
    if platform in [Platform.MAC_ARM64, Platform.MAC_X64]:
        return "latest-mac.yml"
    elif platform == Platform.WIN_X64:
        return "latest.yml"
    else:
        return "latest.json"


@router.get("/", response_model=PlatformListResponse)
async def list_platforms():
    """List all available platforms and their versions"""
    platforms = []

    for platform in Platform:
        yml_name = get_latest_yml_name(platform)
        yml_path = get_oss_path(platform, yml_name)
        available = await asyncio.to_thread(release_exists, yml_path)

        version = None
        if available:
            content = await asyncio.to_thread(get_release_content, yml_path)
            if content:
                # Parse version from YAML content
                for line in content.split("\n"):
                    if line.startswith("version:"):
                        version = line.split(":", 1)[1].strip().strip("'\"")
                        break

        platforms.append(
            PlatformInfo(
                platform=platform,
                version=version,
                available=available,
            )
        )

    return PlatformListResponse(platforms=platforms)


@router.get("/{platform}/latest")
async def get_latest_version(platform: Platform):
    """Get latest version info for a platform (returns YAML/JSON content)

    This endpoint is used by electron-updater to check for updates.
    """
    yml_name = get_latest_yml_name(platform)
    yml_path = get_oss_path(platform, yml_name)

    content = await asyncio.to_thread(get_release_content, yml_path)
    if not content:
        raise HTTPException(status_code=404, detail=f"No release found for {platform.value}")

    # Determine content type
    content_type = "text/yaml" if yml_name.endswith(".yml") else "application/json"

    return PlainTextResponse(content=content, media_type=content_type)


@router.get("/latest-mac.yml")
async def get_latest_mac_yml():
    """Root-level endpoint for electron-updater macOS

    electron-updater looks for latest-mac.yml at the publish URL root.
    We serve from mac-arm64 as the primary (yml contains entries for both archs).
    """
    yml_path = f"{RELEASES_PREFIX}/mac-arm64/latest-mac.yml"
    content = await asyncio.to_thread(get_release_content, yml_path)

    if not content:
        # Fallback to mac-x64
        yml_path = f"{RELEASES_PREFIX}/mac-x64/latest-mac.yml"
        content = await asyncio.to_thread(get_release_content, yml_path)

    if not content:
        raise HTTPException(status_code=404, detail="No macOS release found")

    return PlainTextResponse(content=content, media_type="text/yaml")


@router.get("/latest.yml")
async def get_latest_win_yml():
    """Root-level endpoint for electron-updater Windows

    electron-updater looks for latest.yml at the publish URL root.
    """
    yml_path = f"{RELEASES_PREFIX}/win-x64/latest.yml"
    content = await asyncio.to_thread(get_release_content, yml_path)

    if not content:
        raise HTTPException(status_code=404, detail="No Windows release found")

    return PlainTextResponse(content=content, media_type="text/yaml")


@router.get("/{platform}/latest-mac.yml")
async def get_platform_latest_mac_yml(platform: Platform):
    """Platform-specific endpoint for electron-updater macOS"""
    if platform not in [Platform.MAC_ARM64, Platform.MAC_X64]:
        raise HTTPException(status_code=404, detail="Not a macOS platform")

    return await get_latest_version(platform)


@router.get("/{platform}/latest.yml")
async def get_platform_latest_win_yml(platform: Platform):
    """Platform-specific endpoint for electron-updater Windows"""
    if platform != Platform.WIN_X64:
        raise HTTPException(status_code=404, detail="Not a Windows platform")

    return await get_latest_version(platform)


@router.get("/{filename:path}")
async def download_file_root(filename: str):
    """Root-level file download endpoint for electron-updater

    electron-updater requests files directly from the publish URL root.
    We detect the platform from the filename pattern.
    """
    if not validate_filename(filename):
        raise HTTPException(status_code=400, detail="Invalid filename")

    # Detect platform from filename
    platform_path = None
    # macOS ZIP files (for auto-update)
    # electron-builder 命名规则: arm64 = *-arm64-mac.zip, x64 = *-mac.zip (无 -x64-)
    if filename.endswith("-arm64-mac.zip") or filename.endswith("-arm64-mac.zip.blockmap"):
        platform_path = "mac-arm64"
    elif filename.endswith("-mac.zip") or filename.endswith("-mac.zip.blockmap"):
        # x64 mac zip 没有 -x64- 后缀，直接是 -mac.zip
        platform_path = "mac-x64"
    # macOS DMG files (for manual download)
    elif filename.endswith("-arm64.dmg") or filename.endswith("-arm64.dmg.blockmap"):
        platform_path = "mac-arm64"
    elif filename.endswith("-x64.dmg") or filename.endswith("-x64.dmg.blockmap"):
        platform_path = "mac-x64"
    # Windows files
    elif filename.endswith("-setup.exe") or filename.endswith(".exe.blockmap"):
        platform_path = "win-x64"
    elif filename.endswith(".yml") or filename.endswith(".yaml"):
        # yml files handled by specific endpoints
        raise HTTPException(status_code=404, detail="Use specific yml endpoints")

    if not platform_path:
        raise HTTPException(status_code=404, detail="Unknown file type")

    file_path = f"{RELEASES_PREFIX}/{platform_path}/{filename}"

    if not await asyncio.to_thread(release_exists, file_path):
        logger.warning(f"Release file not found | path={file_path}")
        raise HTTPException(status_code=404, detail="File not found")

    download_url = await asyncio.to_thread(generate_release_download_url, file_path, 3600)
    logger.info(f"Redirecting to download | filename={filename}")
    return RedirectResponse(url=download_url, status_code=302)


@router.get("/{platform}/{filename}")
async def download_file(platform: Platform, filename: str):
    """Download a release file from specific platform path

    Redirects to OSS signed URL for actual download.
    """
    if not validate_filename(filename):
        raise HTTPException(status_code=400, detail="Invalid filename")

    file_path = get_oss_path(platform, filename)

    if not await asyncio.to_thread(release_exists, file_path):
        logger.warning(f"Release file not found | platform={platform.value} | filename={filename}")
        raise HTTPException(status_code=404, detail="File not found")

    # Generate signed URL with 1 hour expiry
    download_url = await asyncio.to_thread(generate_release_download_url, file_path, 3600)

    logger.info(f"Redirecting to download | platform={platform.value} | filename={filename}")
    return RedirectResponse(url=download_url, status_code=302)
