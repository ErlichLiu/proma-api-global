import asyncio
import re
from typing import Optional

import yaml
from fastapi import APIRouter, HTTPException, Query

from app.core.logger import logger
from app.schemas.release import (
    HistoryReleasesResponse,
    LatestReleaseResponse,
    PlatformRelease,
    ReleaseInfo,
)
from app.schemas.update import Platform
from app.services.oss import (
    generate_release_download_url,
    get_release_content,
    list_release_objects,
)

router = APIRouter()

# OSS path prefix for release
RELEASES_PREFIX = "releases"


def get_yml_path(platform: Platform) -> str:
    """Get the yml file path for a platform"""
    if platform in [Platform.MAC_ARM64, Platform.MAC_X64]:
        return f"{RELEASES_PREFIX}/{platform.value}/latest-mac.yml"
    elif platform == Platform.WIN_X64:
        return f"{RELEASES_PREFIX}/{platform.value}/latest.yml"
    return ""


def get_dmg_path(platform: Platform, filename: str) -> str:
    """Get the download file path for a platform"""
    return f"{RELEASES_PREFIX}/{platform.value}/{filename}"


def parse_yml_content(content: str, platform: Platform) -> Optional[dict]:
    """Parse yml content and extract release info

    electron-builder yml format:
    version: 1.0.0
    files:
      - url: Proma-1.0.0-arm64.dmg
        sha512: abc123...
        size: 123456789
    path: Proma-1.0.0-arm64.dmg
    sha512: abc123...
    releaseDate: '2024-12-30T10:00:00.000Z'
    """
    try:
        data = yaml.safe_load(content)
        if not data:
            return None

        version = data.get("version", "")
        release_date = data.get("releaseDate", "")

        # Get file info - prefer from 'files' array for size
        file_name = data.get("path", "")
        sha512 = data.get("sha512", "")
        file_size = 0

        # For macOS, find the correct arch file from files array
        files = data.get("files", [])
        if files:
            # Find matching file for this platform
            target_suffix = None
            if platform == Platform.MAC_ARM64:
                target_suffix = "-arm64.dmg"
            elif platform == Platform.MAC_X64:
                target_suffix = "-x64.dmg"
            elif platform == Platform.WIN_X64:
                target_suffix = ".exe"

            for f in files:
                url = f.get("url", "")
                if target_suffix and target_suffix in url:
                    file_name = url
                    sha512 = f.get("sha512", sha512)
                    file_size = f.get("size", 0)
                    break

            # Fallback to first file if no match
            if not file_size and files:
                file_name = files[0].get("url", file_name)
                sha512 = files[0].get("sha512", sha512)
                file_size = files[0].get("size", 0)

        return {
            "version": version,
            "releaseDate": release_date,
            "fileName": file_name,
            "sha512": sha512,
            "fileSize": file_size,
        }
    except yaml.YAMLError as e:
        logger.error(f"YAML parse error | platform={platform.value} | error={str(e)}")
        return None


async def get_platform_release(platform: Platform) -> Optional[PlatformRelease]:
    """Get release info for a specific platform"""
    yml_path = get_yml_path(platform)
    if not yml_path:
        return None

    content = await asyncio.to_thread(get_release_content, yml_path)
    if not content:
        return None

    parsed = parse_yml_content(content, platform)
    if not parsed:
        return None

    # Generate download URL
    file_path = get_dmg_path(platform, parsed["fileName"])
    download_url = await asyncio.to_thread(generate_release_download_url, file_path, 3600)

    return PlatformRelease(
        version=parsed["version"],
        fileName=parsed["fileName"],
        fileSize=parsed["fileSize"],
        downloadUrl=download_url,
        sha512=parsed["sha512"] if parsed["sha512"] else None,
    )


@router.get("/latest", response_model=LatestReleaseResponse)
async def get_latest_release():
    """Get latest release info for all platforms

    This is a public API endpoint, no authentication required.
    Returns release information including signed download URLs for each platform.
    """
    # Fetch all platforms in parallel
    platforms_to_fetch = [Platform.MAC_ARM64, Platform.MAC_X64, Platform.WIN_X64]
    results = await asyncio.gather(
        *[get_platform_release(p) for p in platforms_to_fetch], return_exceptions=True
    )

    # Build platforms dict
    platforms: dict[str, PlatformRelease] = {}
    version = ""
    release_date = ""

    for platform, result in zip(platforms_to_fetch, results):
        if isinstance(result, Exception):
            logger.error(f"Failed to get release | platform={platform.value} | error={str(result)}")
            continue
        if result:
            platforms[platform.value] = result
            # Use first available version/date as the main release info
            if not version:
                version = result.version
            if not release_date:
                # Get release date from yml - need to re-fetch
                yml_path = get_yml_path(platform)
                content = await asyncio.to_thread(get_release_content, yml_path)
                if content:
                    parsed = parse_yml_content(content, platform)
                    if parsed and parsed.get("releaseDate"):
                        release_date = parsed["releaseDate"]

    if not platforms:
        raise HTTPException(status_code=404, detail="No releases found")

    return LatestReleaseResponse(
        release=ReleaseInfo(
            version=version,
            releaseDate=release_date or "",
            platforms=platforms,
        )
    )


def extract_version_from_filename(filename: str) -> Optional[str]:
    """Extract version number from filename

    Examples:
        proma-0.3.6-arm64.dmg -> 0.3.6
        proma-0.3.6-x64.dmg -> 0.3.6
        proma-0.3.6-setup.exe -> 0.3.6
    """
    match = re.search(r"proma-(\d+\.\d+\.\d+)", filename, re.IGNORECASE)
    return match.group(1) if match else None


async def get_platform_history(
    platform: Platform, limit: int, exclude_version: str
) -> list[tuple[str, str, int, str]]:
    """Get history releases for a specific platform

    Returns:
        List of tuples (version, filename, size, last_modified) sorted by version descending
    """
    prefix = f"{RELEASES_PREFIX}/{platform.value}/"

    # Determine file extension
    if platform in [Platform.MAC_ARM64, Platform.MAC_X64]:
        extension = ".dmg"
    else:
        extension = ".exe"

    # List all files
    objects = await asyncio.to_thread(list_release_objects, prefix, max_keys=100)

    # Extract versions from filenames
    versions_map: dict[str, tuple[str, int, str]] = {}  # version -> (filename, size, last_modified)

    for obj_path, size, last_modified in objects:
        filename = obj_path.split("/")[-1]

        # Skip yml files and other non-installer files
        if not filename.endswith(extension):
            continue

        version = extract_version_from_filename(filename)
        if not version or version == exclude_version:
            continue

        # Keep the latest file for each version (in case of duplicates)
        if version not in versions_map or last_modified > versions_map[version][2]:
            versions_map[version] = (filename, size, last_modified)

    # Sort by version (descending)
    def version_key(v: str) -> tuple[int, ...]:
        return tuple(map(int, v.split(".")))

    sorted_versions = sorted(versions_map.keys(), key=version_key, reverse=True)[:limit]

    return [(v, *versions_map[v]) for v in sorted_versions]


@router.get("/history", response_model=HistoryReleasesResponse)
async def get_history_releases(limit: int = Query(3, ge=1, le=10)):
    """Get history releases (excluding the latest version)

    This is a public API endpoint, no authentication required.
    Returns up to `limit` historical releases with download URLs.

    Args:
        limit: Number of historical releases to return (1-10, default 3)
    """
    # Get current latest version to exclude from history
    try:
        latest_response = await get_latest_release()
        latest_version = latest_response.release.version
    except Exception as e:
        logger.error(f"Failed to get latest version | error={str(e)}")
        latest_version = ""

    # Fetch history for all platforms in parallel
    platforms_to_fetch = [Platform.MAC_ARM64, Platform.MAC_X64, Platform.WIN_X64]
    results = await asyncio.gather(
        *[get_platform_history(p, limit, latest_version) for p in platforms_to_fetch],
        return_exceptions=True,
    )

    # Build version map: version -> {platform -> PlatformRelease}
    version_map: dict[str, dict[str, PlatformRelease]] = {}

    for platform, result in zip(platforms_to_fetch, results):
        if isinstance(result, Exception):
            logger.error(f"Failed to get history | platform={platform.value} | error={str(result)}")
            continue

        for version, filename, size, last_modified in result:
            if version not in version_map:
                version_map[version] = {}

            # Generate download URL
            file_path = get_dmg_path(platform, filename)
            download_url = await asyncio.to_thread(generate_release_download_url, file_path, 3600)

            version_map[version][platform.value] = PlatformRelease(
                version=version,
                fileName=filename,
                fileSize=size,
                downloadUrl=download_url,
                sha512=None,  # Not available for history releases
            )

    # Convert to ReleaseInfo list, sorted by version
    def version_key(v: str) -> tuple[int, ...]:
        return tuple(map(int, v.split(".")))

    sorted_versions = sorted(version_map.keys(), key=version_key, reverse=True)

    releases = [
        ReleaseInfo(
            version=version,
            releaseDate="",  # Not available from OSS metadata
            platforms=version_map[version],
        )
        for version in sorted_versions
    ]

    return HistoryReleasesResponse(releases=releases)
