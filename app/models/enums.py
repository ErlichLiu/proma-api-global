from enum import Enum


class Role(str, Enum):
    USER = "USER"
    ADMIN = "ADMIN"
    SUPER_ADMIN = "SUPER_ADMIN"


class UserStatus(str, Enum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    DISABLED = "DISABLED"


class MessageRole(str, Enum):
    user = "user"
    assistant = "assistant"
    system = "system"


class ReasoningType(str, Enum):
    THINKING_SUFFIX = "THINKING_SUFFIX"
    THINKING_CONFIG = "THINKING_CONFIG"
    REASONING_EFFORT = "REASONING_EFFORT"
    DEFAULT_SUPPORT = "DEFAULT_SUPPORT"


class TokenType(str, Enum):
    EMAIL_VERIFICATION = "EMAIL_VERIFICATION"
    PASSWORD_RESET = "PASSWORD_RESET"


class BillingMode(str, Enum):
    PREPAID = "PREPAID"
    SUBSCRIPTION = "SUBSCRIPTION"


class SubscriptionPlan(str, Enum):
    LITE = "LITE"
    STANDARD = "STANDARD"
    PRO = "PRO"
    MAX = "MAX"


class TransactionType(str, Enum):
    TRANSFER_IN = "TRANSFER_IN"
    RECHARGE = "RECHARGE"
    SUBSCRIPTION = "SUBSCRIPTION"
    REFUND = "REFUND"
    ADJUSTMENT = "ADJUSTMENT"
    WELCOME_BONUS = "WELCOME_BONUS"  # 新用户首次登录奖励


class TransactionStatus(str, Enum):
    PENDING = "PENDING"
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"


class PaymentChannel(str, Enum):
    WECHAT = "WECHAT"
    STRIPE = "STRIPE"
    MANUAL = "MANUAL"


class PaymentStatus(str, Enum):
    PENDING = "PENDING"
    PAID = "PAID"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    EXPIRED = "EXPIRED"
    REFUNDED = "REFUNDED"


class MultimodalModelType(str, Enum):
    SPEECH_RECOGNITION = "SPEECH_RECOGNITION"
    SPEECH_GENERATION = "SPEECH_GENERATION"
    IMAGE_GENERATION = "IMAGE_GENERATION"
    VIDEO_GENERATION = "VIDEO_GENERATION"


class BillingUnit(str, Enum):
    HOUR = "HOUR"
    MINUTE = "MINUTE"
    SECOND = "SECOND"
    IMAGE = "IMAGE"
    CHARACTER = "CHARACTER"
    TOKEN = "TOKEN"


class SpeechUsageStatus(str, Enum):
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"


class ApiKeyType(str, Enum):
    SYSTEM = "SYSTEM"  # System-generated for internal use (Electron Agent)
    CUSTOM = "CUSTOM"  # User-created, can be managed by user


class SubscriptionOrderStatus(str, Enum):
    PENDING = "PENDING"
    ACTIVE = "ACTIVE"
    EXPIRED = "EXPIRED"
    CANCELLED = "CANCELLED"


class ApiKeyStatus(str, Enum):
    ACTIVE = "ACTIVE"
    DISABLED = "DISABLED"
    EXPIRED = "EXPIRED"
