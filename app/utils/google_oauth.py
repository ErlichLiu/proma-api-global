import secrets
from typing import Optional
from urllib.parse import urlencode

import httpx
from pydantic import BaseModel

from app.config import settings


class GoogleUserInfo(BaseModel):
    sub: str  # Google user ID
    email: str
    email_verified: bool = True
    name: Optional[str] = None
    picture: Optional[str] = None
    given_name: Optional[str] = None
    family_name: Optional[str] = None


def generate_state() -> str:
    """Generate a random state for OAuth"""
    return secrets.token_urlsafe(32)


def get_google_auth_url(redirect_uri: str, state: str) -> str:
    """Generate Google OAuth authorization URL

    Users' browsers access Google directly, no proxy needed for authorization.
    """
    params = {
        "client_id": settings.GOOGLE_CLIENT_ID,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": "openid email profile",
        "access_type": "offline",
        "prompt": "consent",
        "state": state,
    }
    return f"https://accounts.google.com/o/oauth2/v2/auth?{urlencode(params)}"


async def exchange_code_for_tokens(code: str, redirect_uri: str) -> dict:
    """Exchange authorization code for tokens

    Server-to-server request, uses proxy if configured (for China region).
    """
    if settings.GOOGLE_OAUTH_PROXY_URL:
        proxy_url = settings.GOOGLE_OAUTH_PROXY_URL.rstrip("/")
        token_url = f"{proxy_url}/oauth2/token"
    else:
        token_url = "https://oauth2.googleapis.com/token"

    async with httpx.AsyncClient(timeout=30.0) as client:
        response = await client.post(
            token_url,
            data={
                "client_id": settings.GOOGLE_CLIENT_ID,
                "client_secret": settings.GOOGLE_CLIENT_SECRET,
                "code": code,
                "grant_type": "authorization_code",
                "redirect_uri": redirect_uri,
            },
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
            },
        )

        if response.status_code != 200:
            raise Exception(f"Token exchange failed: {response.text}")

        return response.json()


async def get_google_user_info(access_token: str) -> GoogleUserInfo:
    """Get user info from Google

    Server-to-server request, uses proxy if configured (for China region).
    """
    if settings.GOOGLE_OAUTH_PROXY_URL:
        proxy_url = settings.GOOGLE_OAUTH_PROXY_URL.rstrip("/")
        userinfo_url = f"{proxy_url}/userinfo/oauth2/v3/userinfo"
    else:
        userinfo_url = "https://openidconnect.googleapis.com/v1/userinfo"

    headers = {
        "Authorization": f"Bearer {access_token}",
    }

    # Add API secret if configured (for protected proxy)
    if settings.GOOGLE_OAUTH_PROXY_SECRET:
        headers["X-API-Secret"] = settings.GOOGLE_OAUTH_PROXY_SECRET

    async with httpx.AsyncClient(timeout=30.0) as client:
        response = await client.get(userinfo_url, headers=headers)

        if response.status_code != 200:
            raise Exception(f"Failed to get user info: {response.text}")

        return GoogleUserInfo(**response.json())


def is_google_oauth_configured() -> bool:
    """Check if Google OAuth is configured"""
    return bool(settings.GOOGLE_CLIENT_ID and settings.GOOGLE_CLIENT_SECRET)
