"""
Tool Pricing Configuration

Defines pricing for AI tool calls (web search, image generation, etc.).
Each tool call is charged a fixed fee in addition to model token costs.
"""

from dataclasses import dataclass
from decimal import Decimal
from typing import Optional


@dataclass
class ToolPricing:
    """Tool call pricing configuration"""

    name: str  # Tool name (must match function name)
    cost_per_call: Decimal  # Cost per invocation
    description: str  # Human-readable description
    is_active: bool = True  # Whether this tool is enabled


# Tool pricing table - extensible for future tools
TOOL_PRICING_TABLE: dict[str, ToolPricing] = {
    "web_search_direct": ToolPricing(
        name="web_search_direct",
        cost_per_call=Decimal("0.018"),
        description="Web search via Tavily API (Electron direct endpoint)",
    ),
}

# Image generation pricing: (model, image_size) -> cost USD
IMAGE_GENERATION_PRICING: dict[tuple[str, str], Decimal] = {
    # Nano Banana 2 (gemini-3.1-flash-image-preview)
    ("gemini-3.1-flash-image-preview", "auto"): Decimal("0.10"),
    ("gemini-3.1-flash-image-preview", "1K"): Decimal("0.15"),
    ("gemini-3.1-flash-image-preview", "2K"): Decimal("0.18"),
    ("gemini-3.1-flash-image-preview", "4K"): Decimal("0.30"),
    # Nano Banana Pro (gemini-3-pro-image-preview)
    ("gemini-3-pro-image-preview", "auto"): Decimal("0.20"),
    ("gemini-3-pro-image-preview", "1K"): Decimal("0.20"),
    ("gemini-3-pro-image-preview", "2K"): Decimal("0.20"),
    ("gemini-3-pro-image-preview", "4K"): Decimal("0.40"),
}

ALLOWED_IMAGE_MODELS = frozenset(k[0] for k in IMAGE_GENERATION_PRICING)


def get_image_generation_cost(model: str, image_size: str) -> Optional[Decimal]:
    """
    Get the cost for an image generation call.

    Args:
        model: Model ID
        image_size: Image size ("auto", "1K", "2K", "4K")

    Returns:
        Cost in USD, or None if model/size combination is not configured.
    """
    return IMAGE_GENERATION_PRICING.get((model, image_size))


def get_tool_cost(tool_name: str) -> Optional[Decimal]:
    """
    Get the cost for a tool call.

    Args:
        tool_name: Name of the tool

    Returns:
        Cost per call if tool exists and is active, None otherwise
    """
    pricing = TOOL_PRICING_TABLE.get(tool_name)
    if pricing and pricing.is_active:
        return pricing.cost_per_call
    return None


def get_tool_pricing(tool_name: str) -> Optional[ToolPricing]:
    """
    Get the full pricing configuration for a tool.

    Args:
        tool_name: Name of the tool

    Returns:
        ToolPricing if tool exists, None otherwise
    """
    return TOOL_PRICING_TABLE.get(tool_name)


def list_active_tools() -> list[ToolPricing]:
    """
    Get all active tool pricing configurations.

    Returns:
        List of active ToolPricing entries
    """
    return [pricing for pricing in TOOL_PRICING_TABLE.values() if pricing.is_active]
