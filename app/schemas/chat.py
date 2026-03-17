from typing import Any, Dict, List, Optional, Union

from pydantic import BaseModel

from app.schemas.message import ContentPart

# =============================================================================
# Tool Calling Schemas (OpenAI-compatible)
# =============================================================================


class FunctionDefinition(BaseModel):
    name: str
    description: Optional[str] = None
    parameters: Optional[Dict[str, Any]] = None


class ToolDefinition(BaseModel):
    type: str = "function"
    function: FunctionDefinition


class ToolCallFunction(BaseModel):
    name: str
    arguments: str


class ToolCall(BaseModel):
    id: str
    type: str = "function"
    function: ToolCallFunction


# =============================================================================
# Chat Messages & Request
# =============================================================================


class ChatMessage(BaseModel):
    role: str  # "user", "assistant", "system", "tool"
    content: Union[str, List[ContentPart], None] = None
    tool_calls: Optional[List[ToolCall]] = None  # assistant messages with tool calls
    tool_call_id: Optional[str] = None  # tool result messages


class ChatRequest(BaseModel):
    messages: List[ChatMessage]
    model: str
    conversationId: Optional[str] = None
    thinkingEnabled: bool = False
    systemPrompt: Optional[str] = None
    tools: Optional[List[ToolDefinition]] = None
    tool_choice: Optional[Union[str, Dict[str, Any]]] = None
