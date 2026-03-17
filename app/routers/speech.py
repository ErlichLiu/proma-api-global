"""
Speech Recognition Endpoints

Provides speech-to-text services:
- WebSocket streaming: Doubao ASR (real-time)
- HTTP non-streaming: Groq Whisper (batch)
"""

import asyncio
import time
from decimal import Decimal
from typing import Optional

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    UploadFile,
    WebSocket,
    WebSocketDisconnect,
    status,
)
from jose import JWTError, jwt
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.logger import logger
from app.database import AsyncSessionLocal, get_async_db
from app.dependencies import get_current_active_user
from app.models import BillingUnit, SpeechUsageLog, SpeechUsageStatus, User
from app.services.doubao_asr import DoubaoASRClient
from app.services.groq_asr import GroqASRClient
from app.services.multimodal_pricing import get_model_price
from app.services.subscription import async_deduct_from_subscriptions
from app.utils.cuid import generate_cuid

router = APIRouter(prefix="/speech", tags=["speech"])

# Default model IDs
DEFAULT_DOUBAO_MODEL_ID = "doubao-asr-bigmodel"
DEFAULT_GROQ_MODEL_ID = "groq-whisper-large-v3-turbo"


class TranscriptionResponse(BaseModel):
    """Response model for transcription endpoint"""

    text: str
    duration: float
    language: Optional[str] = None
    cost: float


async def get_user_from_token(token: str, db: AsyncSession) -> Optional[User]:
    """Verify JWT token and return user"""
    try:
        payload = jwt.decode(token, settings.AUTH_SECRET, algorithms=["HS256"])
        user_id: str = payload.get("sub")
        if user_id is None:
            return None

        from sqlalchemy import select

        result = await db.execute(select(User).where(User.id == user_id))
        user = result.scalar_one_or_none()
        return user
    except JWTError:
        return None


async def calculate_cost(
    model_id: str,
    duration_seconds: float,
    db: AsyncSession,
) -> tuple[Decimal, str]:
    """
    Calculate cost based on model pricing from database.

    Returns:
        Tuple of (cost, model_name)
    """
    model = await get_model_price(model_id, db)
    if not model:
        # Fallback: use default pricing ($1/hour)
        cost = Decimal(str(duration_seconds / 3600))
        return cost, "Unknown Model"

    # Calculate based on billing unit
    if model.billingUnit == BillingUnit.HOUR:
        cost = model.pricePerUnit * Decimal(str(duration_seconds / 3600))
    elif model.billingUnit == BillingUnit.MINUTE:
        cost = model.pricePerUnit * Decimal(str(duration_seconds / 60))
    elif model.billingUnit == BillingUnit.SECOND:
        cost = model.pricePerUnit * Decimal(str(duration_seconds))
    else:
        # Default to per-second
        cost = Decimal(str(duration_seconds / 3600))

    return cost, model.name


@router.post("/transcribe", response_model=TranscriptionResponse)
async def transcribe_audio(
    file: UploadFile = File(..., description="Audio file (FLAC, MP3, M4A, OGG, WAV, WEBM)"),
    language: Optional[str] = Form(None, description="ISO-639-1 language code (e.g., 'zh', 'en')"),
    model_id: str = Form(DEFAULT_GROQ_MODEL_ID, description="Model ID for pricing"),
    user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_async_db),
):
    """
    Non-streaming speech transcription using Groq Whisper.

    Accepts audio file upload and returns transcribed text.
    Billing is based on audio duration.

    Supported formats: FLAC, MP3, M4A, MPEG, MPGA, OGG, WAV, WEBM
    Max file size: 25MB
    """
    start_time = time.time()
    error_message: Optional[str] = None
    usage_status = SpeechUsageStatus.SUCCESS
    duration_seconds = 0.0
    transcribed_text = ""
    detected_language = None

    try:
        # Check user balance
        if user.credits <= 0:
            raise HTTPException(
                status_code=402,
                detail={
                    "code": "INSUFFICIENT_BALANCE",
                    "message": "Insufficient balance for speech recognition",
                },
            )

        # Read audio file
        audio_data = await file.read()
        filename = file.filename or "audio.webm"

        logger.info(
            f"Transcription request: user={user.id}, file={filename}, size={len(audio_data)}"
        )

        # Call Groq API
        client = GroqASRClient()
        result = await client.transcribe(
            audio_data=audio_data,
            filename=filename,
            language=language,
        )

        transcribed_text = result.text
        duration_seconds = result.duration
        detected_language = result.language

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Transcription error: {e}")
        error_message = str(e)
        usage_status = SpeechUsageStatus.FAILED
        raise HTTPException(
            status_code=500,
            detail={
                "code": "TRANSCRIPTION_ERROR",
                "message": str(e),
            },
        )
    finally:
        # Get model info for logging
        model = await get_model_price(model_id, db)
        model_name = model.name if model else "Groq Whisper"

        # Calculate cost based on audio duration (not processing time)
        if usage_status == SpeechUsageStatus.SUCCESS and duration_seconds > 0:
            cost, _ = await calculate_cost(model_id, duration_seconds, db)
            remaining = await async_deduct_from_subscriptions(db, user.id, cost)
            if remaining > Decimal("0"):
                user.credits = max(Decimal("0"), user.credits - remaining)
        else:
            cost = Decimal("0")

        # Record usage log
        usage_log = SpeechUsageLog(
            id=generate_cuid(),
            userId=user.id,
            modelId=model_id,
            modelName=model_name,
            durationSeconds=duration_seconds,
            cost=cost,
            status=usage_status,
            errorMessage=error_message,
        )
        db.add(usage_log)
        await db.commit()

        processing_time = time.time() - start_time
        logger.info(
            f"Transcription ended: user={user.id}, status={usage_status.value}, "
            f"audio_duration={duration_seconds:.2f}s, processing_time={processing_time:.2f}s, "
            f"cost=${cost:.6f}"
        )

    return TranscriptionResponse(
        text=transcribed_text,
        duration=duration_seconds,
        language=detected_language,
        cost=float(cost),
    )


@router.websocket("/recognize")
async def speech_recognize_streaming(
    websocket: WebSocket,
    token: str,
    model_id: str = DEFAULT_DOUBAO_MODEL_ID,
):
    """
    WebSocket endpoint for real-time speech recognition.

    Query Parameters:
        token: JWT authentication token
        model_id: Optional model ID (default: doubao-asr-bigmodel)

    Protocol:
        1. Client sends binary audio data (PCM 16kHz 16bit mono)
        2. Server sends JSON recognition results: {"text": "...", "is_final": bool}
        3. Client sends empty message or closes connection to stop
        4. Server sends final result and closes connection
    """
    # Get database session
    async with AsyncSessionLocal() as db:
        # Authenticate user
        user = await get_user_from_token(token, db)
        if not user:
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return

        # Check user balance
        if user.credits <= 0:
            await websocket.accept()
            await websocket.send_json(
                {
                    "error": {
                        "code": "INSUFFICIENT_BALANCE",
                        "message": "Insufficient balance for speech recognition",
                    }
                }
            )
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return

        # Accept WebSocket connection
        await websocket.accept()
        logger.info(f"Speech recognition started for user {user.id}")

        # Initialize ASR client
        asr_client: Optional[DoubaoASRClient] = None
        start_time = time.time()
        total_text = ""
        error_message: Optional[str] = None
        usage_status = SpeechUsageStatus.SUCCESS

        try:
            # Connect to Doubao ASR
            asr_client = DoubaoASRClient()
            await asr_client.connect()
            await asr_client.start_recognition()

            # Create task for receiving ASR results
            async def forward_results():
                nonlocal total_text
                try:
                    async for result in asr_client.receive_results():
                        await websocket.send_json(
                            {
                                "text": result.text,
                                "is_final": result.is_final,
                            }
                        )
                        if result.is_final:
                            total_text = result.text
                except Exception as e:
                    logger.error(f"Error forwarding ASR results: {e}")

            # Start result forwarding task
            result_task = asyncio.create_task(forward_results())

            # Receive audio from client and forward to ASR
            while True:
                try:
                    data = await asyncio.wait_for(
                        websocket.receive(),
                        timeout=30.0,  # 30 second timeout
                    )

                    if "bytes" in data:
                        # Audio data
                        audio_data = data["bytes"]
                        if len(audio_data) > 0:
                            await asr_client.send_audio(audio_data)
                    elif "text" in data:
                        # Control message
                        message = data["text"]
                        if message == "stop" or message == "":
                            # Send final audio chunk
                            await asr_client.send_audio(b"", is_last=True)
                            break
                except asyncio.TimeoutError:
                    logger.info("Audio receive timeout, ending session")
                    await asr_client.send_audio(b"", is_last=True)
                    break

            # Wait for result task to complete
            await asyncio.wait_for(result_task, timeout=5.0)

        except WebSocketDisconnect:
            logger.info(f"Client disconnected: user {user.id}")
        except Exception as e:
            logger.error(f"Speech recognition error: {e}")
            error_message = str(e)
            usage_status = SpeechUsageStatus.FAILED
            try:
                await websocket.send_json(
                    {
                        "error": {
                            "code": "ASR_ERROR",
                            "message": str(e),
                        }
                    }
                )
            except Exception:
                pass
        finally:
            # Calculate duration
            end_time = time.time()
            duration_seconds = end_time - start_time

            # Close ASR connection
            if asr_client:
                await asr_client.close()

            # Get model name for logging
            model = await get_model_price(model_id, db)
            model_name = model.name if model else "Unknown Model"

            # Only charge if successful
            if usage_status == SpeechUsageStatus.SUCCESS:
                # Calculate cost and deduct from subscription first, then balance
                cost, _ = await calculate_cost(model_id, duration_seconds, db)
                remaining = await async_deduct_from_subscriptions(db, user.id, cost)
                if remaining > Decimal("0"):
                    user.credits = max(Decimal("0"), user.credits - remaining)
            else:
                # Failed requests are not charged
                cost = Decimal("0")

            # Record usage log (always record for tracking)
            usage_log = SpeechUsageLog(
                id=generate_cuid(),
                userId=user.id,
                modelId=model_id,
                modelName=model_name,
                durationSeconds=duration_seconds,
                cost=cost,
                status=usage_status,
                errorMessage=error_message,
            )
            db.add(usage_log)
            await db.commit()

            logger.info(
                f"Speech recognition ended: user={user.id}, status={usage_status.value}, "
                f"duration={duration_seconds:.2f}s, cost=${cost:.6f}"
            )

            # Close WebSocket
            try:
                await websocket.close()
            except Exception:
                pass
