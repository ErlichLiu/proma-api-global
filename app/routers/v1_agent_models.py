"""
Agent Models API endpoint.

Returns a fixed list of models available for Proma Agent mode.
This is a simple, hardcoded endpoint — no database query needed.
"""

from typing import List, Optional

from fastapi import APIRouter
from pydantic import BaseModel

router = APIRouter()


class AgentModelResponse(BaseModel):
    """Anthropic API compatible model object."""

    type: str = "model"
    id: str
    display_name: str
    created_at: Optional[str] = None


class AgentModelsListResponse(BaseModel):
    """Agent models list response."""

    data: List[AgentModelResponse]


# Hardcoded agent models
AGENT_MODELS: List[AgentModelResponse] = [
    AgentModelResponse(id="claude-haiku-4-5-20251001", display_name="Claude Haiku 4.5"),
    AgentModelResponse(id="claude-opus-4-5-20251101", display_name="Claude Opus 4.5"),
    AgentModelResponse(id="claude-opus-4-6", display_name="Claude Opus 4.6"),
    AgentModelResponse(id="claude-sonnet-4-6", display_name="Claude Sonnet 4.6"),
    AgentModelResponse(id="kimi-k2.5", display_name="Kimi K2.5"),
    AgentModelResponse(id="minimax-m2.5", display_name="MiniMax M2.5"),
]


@router.get("", response_model=AgentModelsListResponse)
async def list_agent_models():
    """
    List available Agent models.

    Returns a fixed set of Claude models supported by Proma Agent mode.
    No authentication required.
    """
    return AgentModelsListResponse(data=AGENT_MODELS)
