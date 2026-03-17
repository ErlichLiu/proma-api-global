from functools import lru_cache
from urllib.parse import quote_plus

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # App
    DEBUG: bool = False  # Set to True to enable API docs
    MAX_REQUEST_BODY_SIZE: int = 15 * 1024 * 1024  # 15MB for import endpoint

    # Logging
    LOG_DIR: str = "./logs"
    LOG_LEVEL: str = "DEBUG"
    LOG_FORMAT: str = "color"  # "color" for dev, "json" for production
    LOG_RETENTION_DAYS: int = 14

    # Database
    DATABASE_URL: str = ""
    DATABASE_HOST: str = "localhost"
    DATABASE_PORT: int = 3306
    DATABASE_USER: str = "root"
    DATABASE_PASSWORD: str = ""
    DATABASE_NAME: str = "proma"

    # Database Connection Pool
    DATABASE_POOL_SIZE: int = 5  # 连接池保持的连接数
    DATABASE_MAX_OVERFLOW: int = 5  # 超出 pool_size 后可临时创建的连接数
    DATABASE_POOL_TIMEOUT: int = 30  # 获取连接的超时时间（秒）
    DATABASE_POOL_RECYCLE: int = 3600  # 连接回收时间（秒），避免数据库端超时断开

    # Auth
    AUTH_SECRET: str = ""
    ACCESS_TOKEN_EXPIRE_DAYS: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 90  # Refresh token 有效期更长

    # AI API
    OPENAI_BASE_URL: str = "https://api.openai.com"
    OPENAI_API_KEY: str = ""

    # Anthropic API (for Agent SDK)
    ANTHROPIC_BASE_URL: str = "https://api.anthropic.com"
    ANTHROPIC_API_KEY: str = ""

    # Email (Resend)
    RESEND_API_KEY: str = ""
    EMAIL_FROM: str = "noreply@example.com"

    # Alibaba OSS
    OSS_REGION: str = ""
    OSS_ACCESS_KEY_ID: str = ""
    OSS_ACCESS_KEY_SECRET: str = ""
    OSS_BUCKET: str = ""
    OSS_RELEASES_BUCKET: str = ""  # Separate bucket for app releases (optional)

    # Google OAuth
    GOOGLE_CLIENT_ID: str = ""
    GOOGLE_CLIENT_SECRET: str = ""
    GOOGLE_OAUTH_PROXY_URL: str = ""
    GOOGLE_OAUTH_PROXY_SECRET: str = ""

    # External API for credit transfer
    ERLICH_API_KEY: str = ""
    ERLICH_API_BASE_URL: str = "https://erlich.fun/api"

    # WeChat Pay
    WECHAT_APPID: str = ""
    WECHAT_MCHID: str = ""
    WECHAT_APIV3_KEY: str = ""
    WECHAT_CERT_SERIAL_NO: str = ""
    WECHAT_PRIVATE_KEY_BASE64: str = ""

    # Stripe
    STRIPE_SECRET_KEY: str = ""
    STRIPE_WEBHOOK_SECRET: str = ""
    STRIPE_PRICE_BASIC: str = ""
    STRIPE_PRICE_STANDARD: str = ""
    STRIPE_PRICE_PREMIUM: str = ""
    STRIPE_VIP_COUPON_ID: str = ""

    # OneAPI (for VIP verification)
    ONE_API_URL: str = ""
    ONEAPI_ACCESS_TOKEN: str = ""

    # Doubao ASR (Speech Recognition - Streaming)
    DOUBAO_ASR_ENDPOINT: str = "wss://openspeech.bytedance.com/api/v3/sauc/bigmodel"
    DOUBAO_APP_KEY: str = ""
    DOUBAO_ACCESS_KEY: str = ""
    DOUBAO_RESOURCE_ID: str = ""

    # Groq ASR (Speech Recognition - Non-Streaming)
    GROQ_API_KEY: str = ""

    # Tavily (Web Search)
    TAVILY_API_KEY: str = ""

    # Nano Banana (Image Generation via Gemini)
    NANO_BANANA_BASE_URL: str = "https://generativelanguage.googleapis.com"
    NANO_BANANA_API_KEY: str = ""

    # HTTP Proxy (for services behind firewall)
    HTTP_PROXY_URL: str = ""  # e.g., https://http-proxy-proma.zeabur.app

    # App URL (for callbacks)
    WEB_BASE_URL: str = "http://localhost:5173"
    API_BASE_URL: str = "http://127.0.0.1:8000"

    @property
    def database_url(self) -> str:
        """Get database URL, prefer DATABASE_URL if set.

        Note: If using DATABASE_URL with special characters in password,
        they must be URL-encoded (e.g., @ becomes %40, # becomes %23).
        """
        if self.DATABASE_URL:
            # Convert mysql:// to mysql+pymysql://
            url = self.DATABASE_URL
            if url.startswith("mysql://"):
                url = url.replace("mysql://", "mysql+pymysql://", 1)
            return url
        # URL-encode user and password to handle special characters like @ # etc.
        encoded_user = quote_plus(self.DATABASE_USER)
        encoded_password = quote_plus(self.DATABASE_PASSWORD)
        return (
            f"mysql+pymysql://{encoded_user}:{encoded_password}"
            f"@{self.DATABASE_HOST}:{self.DATABASE_PORT}/{self.DATABASE_NAME}"
        )

    @property
    def async_database_url(self) -> str:
        """Get async database URL for async operations.

        Note: If using DATABASE_URL with special characters in password,
        they must be URL-encoded (e.g., @ becomes %40, # becomes %23).
        """
        if self.DATABASE_URL:
            url = self.DATABASE_URL
            # Handle various mysql URL formats
            if url.startswith("mysql://"):
                url = url.replace("mysql://", "mysql+aiomysql://", 1)
            elif url.startswith("mysql+pymysql://"):
                url = url.replace("mysql+pymysql://", "mysql+aiomysql://", 1)
            return url
        # URL-encode user and password to handle special characters like @ # etc.
        encoded_user = quote_plus(self.DATABASE_USER)
        encoded_password = quote_plus(self.DATABASE_PASSWORD)
        return (
            f"mysql+aiomysql://{encoded_user}:{encoded_password}"
            f"@{self.DATABASE_HOST}:{self.DATABASE_PORT}/{self.DATABASE_NAME}"
        )

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
        extra = "ignore"


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
