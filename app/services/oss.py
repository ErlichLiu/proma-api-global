import uuid
from datetime import datetime

import oss2

from app.config import settings
from app.core.logger import logger


def get_oss_bucket():
    """Get OSS bucket client for general use (images, etc.)"""
    auth = oss2.Auth(settings.OSS_ACCESS_KEY_ID, settings.OSS_ACCESS_KEY_SECRET)
    endpoint = f"https://{settings.OSS_REGION}.aliyuncs.com"
    return oss2.Bucket(auth, endpoint, settings.OSS_BUCKET)


def get_releases_bucket():
    """Get OSS bucket client for app releases

    Uses OSS_RELEASES_BUCKET if configured, otherwise falls back to OSS_BUCKET.
    """
    auth = oss2.Auth(settings.OSS_ACCESS_KEY_ID, settings.OSS_ACCESS_KEY_SECRET)
    endpoint = f"https://{settings.OSS_REGION}.aliyuncs.com"
    bucket_name = settings.OSS_RELEASES_BUCKET or settings.OSS_BUCKET
    return oss2.Bucket(auth, endpoint, bucket_name)


def generate_oss_path(filename: str, prefix: str = "chat-images") -> str:
    """Generate OSS path with date-based structure

    Format: {prefix}/{YYYY}/{MM}/{DD}/{uuid}.{ext}
    """
    now = datetime.utcnow()
    ext = filename.rsplit(".", 1)[-1] if "." in filename else "png"
    unique_id = str(uuid.uuid4())

    return f"{prefix}/{now.year}/{now.month:02d}/{now.day:02d}/{unique_id}.{ext}"


def generate_signed_url(path: str, expires: int = 604800) -> str:
    """Generate signed URL for OSS object

    Args:
        path: Object path in OSS
        expires: URL expiration in seconds (default 7 days)

    Returns:
        Signed URL string
    """
    bucket = get_oss_bucket()
    return bucket.sign_url("GET", path, expires)


def generate_upload_url(path: str, expires: int = 3600, content_type: str = None) -> dict:
    """Generate signed URL for uploading to OSS

    Args:
        path: Target path in OSS
        expires: URL expiration in seconds (default 1 hour)
        content_type: Content type of the file

    Returns:
        Dict with upload URL and final URL
    """
    bucket = get_oss_bucket()

    headers = {}
    if content_type:
        headers["Content-Type"] = content_type

    # slash_safe=True prevents encoding '/' as '%2F' in the path
    upload_url = bucket.sign_url("PUT", path, expires, headers=headers, slash_safe=True)

    logger.info(f"OSS upload URL generated | path={path}")
    return {"uploadUrl": upload_url, "ossPath": path}


def delete_object(path: str) -> bool:
    """Delete an object from OSS

    Args:
        path: Object path in OSS

    Returns:
        True if deleted successfully
    """
    try:
        bucket = get_oss_bucket()
        bucket.delete_object(path)
        logger.info(f"OSS object deleted | path={path}")
        return True
    except Exception as e:
        logger.error(f"OSS delete failed | path={path} | error={str(e)}")
        return False


def extract_path_from_url(url: str) -> str:
    """Extract OSS path from a signed URL"""
    # URL format: https://{bucket}.{region}.aliyuncs.com/{path}?...
    if not url:
        return None

    # Remove query string
    url_without_query = url.split("?")[0]

    # Extract path after bucket domain
    parts = url_without_query.split(".aliyuncs.com/")
    if len(parts) > 1:
        return parts[1]

    return None


def get_object_content(path: str) -> str | None:
    """Read object content from OSS as string

    Args:
        path: Object path in OSS

    Returns:
        Object content as string, or None if not found
    """
    try:
        bucket = get_oss_bucket()
        result = bucket.get_object(path)
        content = result.read().decode("utf-8")
        logger.info(f"OSS object read | path={path}")
        return content
    except oss2.exceptions.NoSuchKey:
        logger.warning(f"OSS object not found | path={path}")
        return None
    except Exception as e:
        logger.error(f"OSS read failed | path={path} | error={str(e)}")
        return None


def generate_download_url(path: str, expires: int = 3600) -> str:
    """Generate public download URL for OSS object

    Args:
        path: Object path in OSS
        expires: URL expiration in seconds (default 1 hour)

    Returns:
        Signed download URL
    """
    bucket = get_oss_bucket()
    url = bucket.sign_url("GET", path, expires)
    logger.info(f"OSS download URL generated | path={path}")
    return url


def object_exists(path: str) -> bool:
    """Check if an object exists in OSS

    Args:
        path: Object path in OSS

    Returns:
        True if object exists
    """
    try:
        bucket = get_oss_bucket()
        return bucket.object_exists(path)
    except Exception as e:
        logger.error(f"OSS exists check failed | path={path} | error={str(e)}")
        return False


def list_objects(prefix: str, max_keys: int = 100) -> list[str]:
    """List objects in OSS with given prefix

    Args:
        prefix: Path prefix to filter objects
        max_keys: Maximum number of objects to return

    Returns:
        List of object paths
    """
    try:
        bucket = get_oss_bucket()
        objects = []
        for obj in oss2.ObjectIterator(bucket, prefix=prefix, max_keys=max_keys):
            objects.append(obj.key)
        return objects
    except Exception as e:
        logger.error(f"OSS list failed | prefix={prefix} | error={str(e)}")
        return []


# Release-specific functions using separate bucket
def get_release_content(path: str) -> str | None:
    """Read release file content from releases bucket

    Args:
        path: Object path in releases bucket

    Returns:
        Object content as string, or None if not found
    """
    try:
        bucket = get_releases_bucket()
        result = bucket.get_object(path)
        content = result.read().decode("utf-8")
        logger.info(f"Release object read | path={path}")
        return content
    except oss2.exceptions.NoSuchKey:
        logger.warning(f"Release object not found | path={path}")
        return None
    except Exception as e:
        logger.error(f"Release read failed | path={path} | error={str(e)}")
        return None


def generate_release_download_url(path: str, expires: int = 3600) -> str:
    """Generate download URL for release file

    Args:
        path: Object path in releases bucket
        expires: URL expiration in seconds (default 1 hour)

    Returns:
        Signed download URL
    """
    bucket = get_releases_bucket()
    # slash_safe=True prevents encoding '/' as '%2F' in the path
    url = bucket.sign_url("GET", path, expires, slash_safe=True)
    logger.info(f"Release download URL generated | path={path}")
    return url


def release_exists(path: str) -> bool:
    """Check if a release file exists

    Args:
        path: Object path in releases bucket

    Returns:
        True if object exists
    """
    try:
        bucket = get_releases_bucket()
        return bucket.object_exists(path)
    except Exception as e:
        logger.error(f"Release exists check failed | path={path} | error={str(e)}")
        return False


def list_release_objects(prefix: str, max_keys: int = 100) -> list[tuple[str, int, str]]:
    """List objects in releases bucket with given prefix

    Args:
        prefix: Path prefix to filter objects
        max_keys: Maximum number of objects to return

    Returns:
        List of tuples (object_path, size, last_modified_iso)
    """
    try:
        bucket = get_releases_bucket()
        objects = []
        for obj in oss2.ObjectIterator(bucket, prefix=prefix, max_keys=max_keys):
            # obj.last_modified is a Unix timestamp
            last_modified = datetime.fromtimestamp(obj.last_modified).isoformat() + "Z"
            objects.append((obj.key, obj.size, last_modified))
        logger.info(f"Release objects listed | prefix={prefix} | count={len(objects)}")
        return objects
    except Exception as e:
        logger.error(f"Release list failed | prefix={prefix} | error={str(e)}")
        return []
