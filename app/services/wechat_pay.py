import base64
import secrets
import time
from datetime import datetime, timedelta
from typing import Optional

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.config import settings
from app.configs.payment import PAYMENT_EXPIRE_MINUTES
from app.core.logger import logger


class WechatPayConfig:
    def __init__(self):
        self.appid = settings.WECHAT_APPID
        self.mchid = settings.WECHAT_MCHID
        self.serial_no = settings.WECHAT_CERT_SERIAL_NO
        self.apiv3_key = settings.WECHAT_APIV3_KEY

        # Decode private key from base64
        if settings.WECHAT_PRIVATE_KEY_BASE64:
            key_bytes = base64.b64decode(
                settings.WECHAT_PRIVATE_KEY_BASE64.replace(" ", "").replace("\n", "")
            )
            self.private_key = serialization.load_pem_private_key(key_bytes, password=None)
        else:
            self.private_key = None

    def is_configured(self) -> bool:
        return bool(
            self.appid and self.mchid and self.serial_no and self.apiv3_key and self.private_key
        )


def get_wechat_config() -> Optional[WechatPayConfig]:
    config = WechatPayConfig()
    if not config.is_configured():
        return None
    return config


def generate_nonce(length: int = 32) -> str:
    chars = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"
    return "".join(secrets.choice(chars) for _ in range(length))


def sign_request(method: str, url: str, timestamp: int, nonce: str, body: str, private_key) -> str:
    message = f"{method}\n{url}\n{timestamp}\n{nonce}\n{body}\n"
    signature = private_key.sign(message.encode("utf-8"), padding.PKCS1v15(), hashes.SHA256())
    return base64.b64encode(signature).decode("utf-8")


def get_authorization_header(method: str, url: str, body: str, config: WechatPayConfig) -> str:
    timestamp = int(time.time())
    nonce = generate_nonce()
    signature = sign_request(method, url, timestamp, nonce, body, config.private_key)

    return (
        f'WECHATPAY2-SHA256-RSA2048 mchid="{config.mchid}",'
        f'nonce_str="{nonce}",signature="{signature}",'
        f'timestamp="{timestamp}",serial_no="{config.serial_no}"'
    )


def generate_order_no() -> str:
    """Generate unique order number: PM_{timestamp}_{random}"""
    timestamp = int(time.time() * 1000)
    random_part = secrets.token_hex(4)
    return f"PM_{timestamp}_{random_part}"


def get_expire_time(minutes: int = PAYMENT_EXPIRE_MINUTES) -> str:
    """Get expiration time in RFC 3339 format for WeChat API."""
    expire_time = datetime.utcnow() + timedelta(minutes=minutes)
    return expire_time.strftime("%Y-%m-%dT%H:%M:%S+00:00")


async def create_native_payment(
    description: str, order_no: str, amount: int, notify_url: str
) -> Optional[dict]:
    """
    Create WeChat Native Pay order.
    Returns: {"code_url": "weixin://..."} or None on failure
    """
    config = get_wechat_config()
    if not config:
        logger.error("WeChat Pay not configured")
        return None

    url = "/v3/pay/transactions/native"
    body_dict = {
        "appid": config.appid,
        "mchid": config.mchid,
        "description": description,
        "out_trade_no": order_no,
        "time_expire": get_expire_time(),
        "notify_url": notify_url,
        "amount": {
            "total": amount,
            "currency": "CNY",
        },
    }

    import json

    body = json.dumps(body_dict, ensure_ascii=False)
    authorization = get_authorization_header("POST", url, body, config)

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                f"https://api.mch.weixin.qq.com{url}",
                content=body,
                headers={
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                    "Authorization": authorization,
                    "User-Agent": "Proma/1.0",
                },
            )

            if response.status_code != 200:
                logger.error(f"WeChat Pay API error: {response.status_code} - {response.text}")
                return None

            return response.json()
    except Exception as e:
        logger.error(f"WeChat Pay request failed: {e}")
        return None


async def query_order(order_no: str) -> Optional[dict]:
    """Query WeChat Pay order status."""
    config = get_wechat_config()
    if not config:
        return None

    url = f"/v3/pay/transactions/out-trade-no/{order_no}?mchid={config.mchid}"
    authorization = get_authorization_header("GET", url, "", config)

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(
                f"https://api.mch.weixin.qq.com{url}",
                headers={
                    "Accept": "application/json",
                    "Authorization": authorization,
                    "User-Agent": "Proma/1.0",
                },
            )

            if response.status_code != 200:
                logger.warning(f"WeChat order query failed: {response.status_code}")
                return None

            return response.json()
    except Exception as e:
        logger.error(f"WeChat order query error: {e}")
        return None


def decrypt_notification(
    ciphertext: str, associated_data: str, nonce: str, apiv3_key: str
) -> Optional[dict]:
    """Decrypt WeChat Pay notification resource."""
    try:
        import json

        key = apiv3_key.encode("utf-8")
        nonce_bytes = nonce.encode("utf-8")
        associated_data_bytes = associated_data.encode("utf-8")
        ciphertext_bytes = base64.b64decode(ciphertext)

        # Last 16 bytes is auth tag
        aesgcm = AESGCM(key)
        plaintext = aesgcm.decrypt(nonce_bytes, ciphertext_bytes, associated_data_bytes)

        return json.loads(plaintext.decode("utf-8"))
    except Exception as e:
        logger.error(f"WeChat notification decrypt failed: {e}")
        return None
