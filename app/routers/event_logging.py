"""
Event Logging Router

Simple stub endpoint for Agent SDK event logging.
Returns empty response to prevent errors.
"""

from typing import Any, List

from fastapi import APIRouter
from pydantic import BaseModel

router = APIRouter()


class EventBatchRequest(BaseModel):
    """Request body for event logging batch endpoint."""

    events: List[Any] = []


@router.post("/batch")
async def log_events_batch(request: EventBatchRequest):
    """
    Receive batch event logs from Agent SDK.
    Returns empty success response - events are not processed.
    """
    return {"success": True}
