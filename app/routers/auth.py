from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.configs.welcome_bonus import WELCOME_BONUS_CONFIG
from app.core.logger import logger
from app.database import get_db
from app.dependencies import get_current_user
from app.models.enums import TokenType, UserStatus
from app.models.user import Account, User
from app.models.verification import OAuthState
from app.schemas.auth import (
    ForgotPasswordRequest,
    LoginRequest,
    RefreshTokenRequest,
    RefreshTokenResponse,
    RegisterRequest,
    ResendCodeRequest,
    ResetPasswordRequest,
    TokenResponse,
    UserInToken,
    VerifyEmailRequest,
    WelcomeBonusResponse,
)
from app.services.auth import create_access_token, create_refresh_token, verify_refresh_token
from app.services.email import (
    can_resend_code,
    create_verification_token,
    send_password_reset_email,
    send_verification_email,
    verify_token,
)
from app.services.welcome_bonus import grant_welcome_bonus
from app.utils.google_oauth import (
    exchange_code_for_tokens,
    generate_state,
    get_google_auth_url,
    get_google_user_info,
    is_google_oauth_configured,
)
from app.utils.password import hash_password, verify_password

router = APIRouter()


@router.post("/register", response_model=TokenResponse)
async def register(request: RegisterRequest, db: Session = Depends(get_db)):
    """Register a new user with email and password"""
    logger.info(f"Registration attempt for email: {request.email}")

    # Check if user already exists
    existing_user = db.query(User).filter(User.email == request.email).first()
    if existing_user:
        # If user is PENDING, allow re-registration (resend verification)
        if existing_user.status == UserStatus.PENDING:
            # Check cooldown
            can_send, remaining = can_resend_code(db, request.email, TokenType.EMAIL_VERIFICATION)
            if not can_send:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=f"Please wait {remaining} seconds before requesting a new code",
                )

            # Update password (user might have forgotten it)
            existing_user.passwordHash = hash_password(request.password)
            if request.name:
                existing_user.name = request.name
            db.commit()
            db.refresh(existing_user)

            # Send new verification email
            code = create_verification_token(db, existing_user.email, TokenType.EMAIL_VERIFICATION)
            send_verification_email(existing_user.email, code, existing_user.name)

            access_token = create_access_token(existing_user)
            logger.info(
                f"Re-registration for PENDING user | user_id={existing_user.id} | email={existing_user.email}"
            )
            return TokenResponse(
                access_token=access_token,
                user=UserInToken.model_validate(existing_user),
                requires_verification=True,
            )

        # User is APPROVED or DISABLED
        logger.warning(f"Registration failed: email already exists | email={request.email}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Email already registered"
        )

    # Create new user
    user = User(
        email=request.email,
        passwordHash=hash_password(request.password),
        name=request.name,
        status=UserStatus.PENDING,  # Requires email verification
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    # Send verification email
    code = create_verification_token(db, user.email, TokenType.EMAIL_VERIFICATION)
    send_verification_email(user.email, code, user.name)

    # Return token (user can login but status is PENDING)
    access_token = create_access_token(user)
    logger.info(f"User registered successfully | user_id={user.id} | email={user.email}")
    return TokenResponse(
        access_token=access_token, user=UserInToken.model_validate(user), requires_verification=True
    )


@router.post("/login", response_model=TokenResponse)
async def login(request: LoginRequest, db: Session = Depends(get_db)):
    """Login with email and password"""
    logger.debug(f"Login attempt | email={request.email}")

    user = db.query(User).filter(User.email == request.email).first()

    if not user or not user.passwordHash:
        logger.warning(f"Login failed: invalid credentials | email={request.email}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password"
        )

    if not verify_password(request.password, user.passwordHash):
        logger.warning(f"Login failed: wrong password | email={request.email}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password"
        )

    if user.status == UserStatus.DISABLED:
        logger.warning(f"Login failed: account disabled | user_id={user.id}")
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is disabled")

    # Grant welcome bonus on first login
    bonus_granted = grant_welcome_bonus(user, db)

    access_token = create_access_token(user)
    refresh_token = create_refresh_token(user)
    logger.info(
        f"Login successful | user_id={user.id} | email={user.email} | bonus_granted={bonus_granted}"
    )
    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        user=UserInToken.model_validate(user),
        requires_verification=user.status == UserStatus.PENDING,
    )


@router.post("/refresh", response_model=RefreshTokenResponse)
async def refresh_access_token(request: RefreshTokenRequest, db: Session = Depends(get_db)):
    """Refresh access token using refresh token.

    This endpoint allows clients to obtain a new access token without requiring
    the user to re-authenticate. The refresh token must be valid and not expired.
    """
    logger.debug("[Auth] Token refresh attempt")

    # Verify the refresh token
    payload = verify_refresh_token(request.refresh_token)
    if not payload:
        logger.warning("[Auth] Token refresh failed: invalid or expired refresh token")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired refresh token",
        )

    # Get the user from the token
    user_id = payload.get("sub")
    if not user_id:
        logger.warning("[Auth] Token refresh failed: no user ID in token")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid refresh token",
        )

    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        logger.warning(f"[Auth] Token refresh failed: user not found | user_id={user_id}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found",
        )

    if user.status == UserStatus.DISABLED:
        logger.warning(f"[Auth] Token refresh failed: account disabled | user_id={user.id}")
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is disabled",
        )

    # Create new tokens
    new_access_token = create_access_token(user)
    new_refresh_token = create_refresh_token(user)  # Token rotation

    logger.info(f"[Auth] Token refreshed successfully | user_id={user.id} | email={user.email}")
    return RefreshTokenResponse(
        access_token=new_access_token,
        refresh_token=new_refresh_token,
    )


@router.post("/verify-email")
async def verify_email(request: VerifyEmailRequest, db: Session = Depends(get_db)):
    """Verify email with 6-digit code"""
    user = db.query(User).filter(User.email == request.email).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    if user.status == UserStatus.APPROVED:
        return {"message": "Email already verified"}

    if not verify_token(db, request.email, request.code, TokenType.EMAIL_VERIFICATION):
        logger.warning(f"Email verification failed: invalid code | email={request.email}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired verification code"
        )

    # Update user status
    user.status = UserStatus.APPROVED
    db.commit()

    logger.info(f"Email verified | user_id={user.id} | email={user.email}")
    return {"message": "Email verified successfully"}


@router.post("/resend-code")
async def resend_code(request: ResendCodeRequest, db: Session = Depends(get_db)):
    """Resend verification code with exponential backoff"""
    user = db.query(User).filter(User.email == request.email).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    if user.status == UserStatus.APPROVED:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Email already verified"
        )

    can_send, remaining = can_resend_code(db, request.email, TokenType.EMAIL_VERIFICATION)
    if not can_send:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Please wait {remaining} seconds before requesting a new code",
        )

    code = create_verification_token(db, request.email, TokenType.EMAIL_VERIFICATION)
    send_verification_email(request.email, code, user.name)

    return {"message": "Verification code sent"}


@router.post("/forgot-password")
async def forgot_password(request: ForgotPasswordRequest, db: Session = Depends(get_db)):
    """Request password reset code with exponential backoff"""
    user = db.query(User).filter(User.email == request.email).first()
    if not user:
        # Return success even if user doesn't exist (security)
        return {"message": "If the email exists, a reset code has been sent"}

    can_send, remaining = can_resend_code(db, request.email, TokenType.PASSWORD_RESET)
    if not can_send:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Please wait {remaining} seconds before requesting a new code",
        )

    code = create_verification_token(db, request.email, TokenType.PASSWORD_RESET)
    send_password_reset_email(request.email, code, user.name)

    return {"message": "If the email exists, a reset code has been sent"}


@router.post("/reset-password")
async def reset_password(request: ResetPasswordRequest, db: Session = Depends(get_db)):
    """Reset password with verification code"""
    user = db.query(User).filter(User.email == request.email).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    if not verify_token(db, request.email, request.code, TokenType.PASSWORD_RESET):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired reset code"
        )

    # Update password
    user.passwordHash = hash_password(request.password)
    db.commit()

    return {"message": "Password reset successfully"}


@router.get("/me", response_model=UserInToken)
async def get_me(current_user: User = Depends(get_current_user)):
    """Get current authenticated user"""
    return UserInToken.model_validate(current_user)


# ============ Google OAuth ============


@router.get("/google")
async def google_login(
    request: Request,
    redirect_url: str = Query(default="/", description="URL to redirect after login"),
    db: Session = Depends(get_db),
):
    """Initiate Google OAuth login"""
    if not is_google_oauth_configured():
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED, detail="Google OAuth is not configured"
        )

    # Generate state and store in database (works across multiple processes)
    state = generate_state()
    oauth_state = OAuthState.create(state=state, redirect_url=redirect_url)
    db.add(oauth_state)
    db.commit()

    # Build callback URL
    # Use X-Forwarded headers if behind proxy, otherwise use request URL
    scheme = request.headers.get("x-forwarded-proto", request.url.scheme)
    host = request.headers.get("x-forwarded-host", request.url.netloc)
    callback_url = f"{scheme}://{host}/api/v1/auth/google/callback"

    # Debug logging for OAuth
    logger.info("[Google OAuth] Initiating login")
    logger.info(f"[Google OAuth] State saved to database: {state}")
    logger.info(f"[Google OAuth] Callback URL (redirect_uri): {callback_url}")
    logger.info(f"[Google OAuth] Frontend redirect_url: {redirect_url}")

    # Get Google authorization URL
    auth_url = get_google_auth_url(callback_url, state)

    return RedirectResponse(url=auth_url)


@router.get("/google/callback")
async def google_callback(
    request: Request, code: str = Query(...), state: str = Query(...), db: Session = Depends(get_db)
):
    """Handle Google OAuth callback"""
    # Debug logging for callback
    logger.info(f"[Google OAuth Callback] Received state: {state}")

    # Verify state from database
    oauth_state = db.query(OAuthState).filter(OAuthState.state == state).first()

    if oauth_state is None:
        logger.error(f"[Google OAuth Callback] State not found in database: {state}")
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid OAuth state")

    # Check if state has expired
    if oauth_state.expiresAt < datetime.utcnow():
        db.delete(oauth_state)
        db.commit()
        logger.error(f"[Google OAuth Callback] State expired: {state}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="OAuth state has expired"
        )

    redirect_url = oauth_state.redirect_url

    # Delete the used state
    db.delete(oauth_state)
    db.commit()
    logger.info(f"[Google OAuth Callback] State validated and removed: {state}")

    try:
        # Build callback URL (must match the one used in authorization)
        scheme = request.headers.get("x-forwarded-proto", request.url.scheme)
        host = request.headers.get("x-forwarded-host", request.url.netloc)
        callback_url = f"{scheme}://{host}/api/v1/auth/google/callback"

        # Exchange code for tokens
        tokens = await exchange_code_for_tokens(code, callback_url)
        access_token = tokens.get("access_token")

        if not access_token:
            raise Exception("No access token received")

        # Get user info from Google
        google_user = await get_google_user_info(access_token)

        # Find or create user
        user = db.query(User).filter(User.email == google_user.email).first()

        if not user:
            # Create new user (OAuth users are auto-approved)
            user = User(
                email=google_user.email,
                name=google_user.name or google_user.email.split("@")[0],
                image=google_user.picture,
                status=UserStatus.APPROVED,  # OAuth users skip email verification
                lastLoginAt=datetime.utcnow(),
            )
            db.add(user)
            db.commit()
            db.refresh(user)

            # Create account link
            account = Account(
                userId=user.id,
                type="oauth",
                provider="google",
                providerAccountId=google_user.sub,
                access_token=access_token,
                refresh_token=tokens.get("refresh_token"),
                expires_at=tokens.get("expires_in"),
                token_type=tokens.get("token_type"),
                scope=tokens.get("scope"),
                id_token=tokens.get("id_token"),
            )
            db.add(account)
            db.commit()
        else:
            # Check if user is disabled
            if user.status == UserStatus.DISABLED:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN, detail="Account is disabled"
                )

            # Auto-approve if pending (OAuth login verifies email)
            if user.status == UserStatus.PENDING:
                user.status = UserStatus.APPROVED

            # Update user info
            user.lastLoginAt = datetime.utcnow()
            if google_user.picture and not user.image:
                user.image = google_user.picture

            # Update or create account link
            account = (
                db.query(Account)
                .filter(Account.userId == user.id, Account.provider == "google")
                .first()
            )

            if account:
                account.access_token = access_token
                account.refresh_token = tokens.get("refresh_token") or account.refresh_token
                account.expires_at = tokens.get("expires_in")
            else:
                account = Account(
                    userId=user.id,
                    type="oauth",
                    provider="google",
                    providerAccountId=google_user.sub,
                    access_token=access_token,
                    refresh_token=tokens.get("refresh_token"),
                    expires_at=tokens.get("expires_in"),
                    token_type=tokens.get("token_type"),
                    scope=tokens.get("scope"),
                    id_token=tokens.get("id_token"),
                )
                db.add(account)

            db.commit()
            db.refresh(user)

        # Grant welcome bonus on first login (for both new and existing users)
        grant_welcome_bonus(user, db)

        # Create JWT tokens
        jwt_token = create_access_token(user)
        jwt_refresh_token = create_refresh_token(user)

        # Redirect to frontend with tokens
        # Frontend will extract tokens from URL and store them
        redirect_with_token = f"{redirect_url}?token={jwt_token}&refresh_token={jwt_refresh_token}"
        return RedirectResponse(url=redirect_with_token)

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Google OAuth failed | error={str(e)}")
        # Redirect with error - use proma:// for Electron or /login for web
        if redirect_url.startswith("proma://"):
            error_redirect = f"{redirect_url}?error=oauth_failed&message={str(e)}"
        else:
            error_redirect = f"/login?error=oauth_failed&message={str(e)}"
        return RedirectResponse(url=error_redirect)


@router.get("/google/status")
async def google_oauth_status():
    """Check if Google OAuth is configured"""
    return {"configured": is_google_oauth_configured()}


@router.get("/welcome-bonus", response_model=WelcomeBonusResponse)
async def get_welcome_bonus_info():
    """获取新手奖励信息(公开接口,无需登录)

    Returns:
        WelcomeBonusResponse: 包含奖励金额、文案等配置信息
    """
    return WelcomeBonusResponse(
        enabled=WELCOME_BONUS_CONFIG.enabled,
        amount=str(WELCOME_BONUS_CONFIG.amount),
        currency=WELCOME_BONUS_CONFIG.currency,
        messages=WELCOME_BONUS_CONFIG.messages,
        descriptions=WELCOME_BONUS_CONFIG.descriptions,
    )
