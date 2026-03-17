import random
import string
from datetime import datetime, timedelta

import resend
from sqlalchemy.orm import Session

from app.config import settings
from app.core.logger import logger
from app.models.enums import TokenType
from app.models.verification import VerificationToken

# Constants matching Proma
VERIFICATION_CODE_LENGTH = 6
VERIFICATION_CODE_EXPIRES_MINUTES = 30

# Exponential backoff cooldowns (in seconds)
BACKOFF_COOLDOWNS = [60, 120, 300, 600]  # 1min, 2min, 5min, 10min (max)


def generate_verification_code() -> str:
    """Generate 6-digit verification code"""
    return "".join(random.choices(string.digits, k=VERIFICATION_CODE_LENGTH))


def create_verification_token(
    db: Session, email: str, token_type: TokenType = TokenType.EMAIL_VERIFICATION
) -> str:
    """Create and store verification token with attempt tracking"""
    # Check for existing token to get attempt count
    existing_token = (
        db.query(VerificationToken)
        .filter(VerificationToken.email == email, VerificationToken.type == token_type)
        .first()
    )

    attempt_count = 1
    if existing_token:
        attempt_count = existing_token.attemptCount + 1
        db.delete(existing_token)
        db.flush()  # Ensure delete is executed before insert to avoid unique key conflict

    code = generate_verification_code()
    expires_at = datetime.utcnow() + timedelta(minutes=VERIFICATION_CODE_EXPIRES_MINUTES)

    token = VerificationToken(
        email=email, code=code, type=token_type, expiresAt=expires_at, attemptCount=attempt_count
    )
    db.add(token)
    db.commit()

    return code


def verify_token(
    db: Session, email: str, code: str, token_type: TokenType = TokenType.EMAIL_VERIFICATION
) -> bool:
    """Verify token and delete if valid"""
    token = (
        db.query(VerificationToken)
        .filter(
            VerificationToken.email == email,
            VerificationToken.code == code,
            VerificationToken.type == token_type,
            VerificationToken.expiresAt > datetime.utcnow(),
        )
        .first()
    )

    if token:
        db.delete(token)
        db.commit()
        return True
    return False


def get_cooldown_seconds(attempt_count: int) -> int:
    """Get cooldown seconds based on attempt count (exponential backoff)"""
    if attempt_count <= 0:
        return BACKOFF_COOLDOWNS[0]
    index = min(attempt_count - 1, len(BACKOFF_COOLDOWNS) - 1)
    return BACKOFF_COOLDOWNS[index]


def can_resend_code(
    db: Session, email: str, token_type: TokenType = TokenType.EMAIL_VERIFICATION
) -> tuple[bool, int]:
    """
    Check if enough time has passed to resend code.
    Returns (can_resend, remaining_seconds)
    """
    token = (
        db.query(VerificationToken)
        .filter(VerificationToken.email == email, VerificationToken.type == token_type)
        .order_by(VerificationToken.createdAt.desc())
        .first()
    )

    if not token:
        return True, 0

    cooldown_seconds = get_cooldown_seconds(token.attemptCount)
    cooldown_end = token.createdAt + timedelta(seconds=cooldown_seconds)
    now = datetime.utcnow()

    if now > cooldown_end:
        return True, 0

    remaining = int((cooldown_end - now).total_seconds())
    return False, remaining


def send_verification_email(email: str, code: str, user_name: str = None):
    """Send verification email using Resend"""
    resend.api_key = settings.RESEND_API_KEY

    name = user_name or email.split("@")[0]
    html = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="utf-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
    </head>
    <body style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; margin: 0; padding: 40px 20px; background: #f5f5f5;">
        <div style="max-width: 480px; margin: 0 auto; background: white; border-radius: 12px; padding: 40px; box-shadow: 0 2px 8px rgba(0,0,0,0.05);">
            <h1 style="font-size: 24px; color: #333; margin: 0 0 24px;">Verify your email</h1>
            <p style="font-size: 16px; color: #666; line-height: 1.6; margin: 0 0 24px;">
                Hi {name},<br><br>
                Use the following code to verify your email address:
            </p>
            <div style="background: #f8f9fa; border-radius: 8px; padding: 24px; text-align: center; margin: 0 0 24px;">
                <span style="font-size: 32px; font-weight: bold; letter-spacing: 8px; color: #333;">{code}</span>
            </div>
            <p style="font-size: 14px; color: #999; margin: 0;">
                This code expires in {VERIFICATION_CODE_EXPIRES_MINUTES} minutes.
            </p>
        </div>
    </body>
    </html>
    """

    try:
        resend.Emails.send(
            {
                "from": settings.EMAIL_FROM,
                "to": [email],
                "subject": f"Proma: Your verification code: {code}",
                "html": html,
            }
        )
        logger.info(f"Verification email sent | to={email}")
    except Exception as e:
        logger.error(f"Failed to send verification email | to={email} | error={str(e)}")
        raise


def send_password_reset_email(email: str, code: str, user_name: str = None):
    """Send password reset email using Resend"""
    resend.api_key = settings.RESEND_API_KEY

    name = user_name or email.split("@")[0]
    html = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="utf-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
    </head>
    <body style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; margin: 0; padding: 40px 20px; background: #f5f5f5;">
        <div style="max-width: 480px; margin: 0 auto; background: white; border-radius: 12px; padding: 40px; box-shadow: 0 2px 8px rgba(0,0,0,0.05);">
            <h1 style="font-size: 24px; color: #333; margin: 0 0 24px;">Reset your password</h1>
            <p style="font-size: 16px; color: #666; line-height: 1.6; margin: 0 0 24px;">
                Hi {name},<br><br>
                Use the following code to reset your password:
            </p>
            <div style="background: #f8f9fa; border-radius: 8px; padding: 24px; text-align: center; margin: 0 0 24px;">
                <span style="font-size: 32px; font-weight: bold; letter-spacing: 8px; color: #333;">{code}</span>
            </div>
            <p style="font-size: 14px; color: #999; margin: 0;">
                This code expires in {VERIFICATION_CODE_EXPIRES_MINUTES} minutes.<br>
                If you didn't request this, please ignore this email.
            </p>
        </div>
    </body>
    </html>
    """

    try:
        resend.Emails.send(
            {
                "from": settings.EMAIL_FROM,
                "to": [email],
                "subject": f"Password reset code: {code}",
                "html": html,
            }
        )
        logger.info(f"Password reset email sent | to={email}")
    except Exception as e:
        logger.error(f"Failed to send password reset email | to={email} | error={str(e)}")
        raise
