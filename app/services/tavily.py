"""
Tavily Web Search Service

This module implements the client for Tavily's Search API.
Provides real-time web search capabilities for AI agents.

API Documentation: https://docs.tavily.com

Supports routing through HTTP proxy when HTTP_PROXY_URL is configured.
"""

from dataclasses import dataclass
from typing import Literal, Optional
from urllib.parse import quote

import httpx

from app.config import settings
from app.core.logger import logger


@dataclass
class TavilySearchResult:
    """Individual search result from Tavily"""

    title: str
    url: str
    content: str
    score: float
    raw_content: Optional[str] = None


@dataclass
class TavilySearchResponse:
    """Complete search response from Tavily"""

    query: str
    answer: Optional[str]
    results: list[TavilySearchResult]
    response_time: float


class TavilySearchService:
    """
    Tavily Web Search Service

    Handles web search via Tavily's API.
    Supports routing through HTTP proxy for network-restricted environments.
    """

    TAVILY_BASE_URL = "https://api.tavily.com"
    SEARCH_PATH = "search"

    def __init__(
        self,
        api_key: Optional[str] = None,
        proxy_url: Optional[str] = None,
    ):
        self.api_key = api_key or settings.TAVILY_API_KEY
        self.proxy_url = proxy_url or settings.HTTP_PROXY_URL

    def _get_request_url(self) -> str:
        """Get the request URL, using proxy if configured."""
        if self.proxy_url:
            # Use proxy's /forward endpoint
            # URL format: {proxy}/forward/{path}?target={base_url}
            encoded_target = quote(self.TAVILY_BASE_URL, safe="")
            return (
                f"{self.proxy_url.rstrip('/')}/forward/{self.SEARCH_PATH}?target={encoded_target}"
            )
        else:
            return f"{self.TAVILY_BASE_URL}/{self.SEARCH_PATH}"

    async def search(
        self,
        query: str,
        search_depth: Literal["basic", "advanced"] = "basic",
        topic: Literal["general", "news", "finance"] = "general",
        max_results: int = 5,
        include_answer: bool = True,
        time_range: Optional[Literal["day", "week", "month", "year"]] = None,
    ) -> TavilySearchResponse:
        """
        Execute a web search.

        Args:
            query: Search query string
            search_depth: "basic" for quick results, "advanced" for comprehensive search
            topic: Category to optimize results - "general", "news", or "finance"
            max_results: Number of results to return (1-20)
            include_answer: Whether to include AI-generated summary
            time_range: Optional time filter for results

        Returns:
            TavilySearchResponse with query results

        Raises:
            Exception: If API call fails
        """
        if not self.api_key:
            raise Exception("Tavily API key is not configured")

        request_body = {
            "api_key": self.api_key,
            "query": query,
            "search_depth": search_depth,
            "topic": topic,
            "max_results": min(max(1, max_results), 20),
            "include_answer": include_answer,
        }

        if time_range:
            request_body["time_range"] = time_range

        request_url = self._get_request_url()
        using_proxy = bool(self.proxy_url)

        logger.info(
            f"Tavily search: query={query[:50]}{'...' if len(query) > 50 else ''}, "
            f"depth={search_depth}, topic={topic}, using_proxy={using_proxy}"
        )

        async with httpx.AsyncClient(timeout=30.0) as client:
            try:
                response = await client.post(
                    request_url,
                    json=request_body,
                    headers={"Content-Type": "application/json"},
                )

                if response.status_code != 200:
                    error_text = response.text
                    logger.error(f"Tavily error: status={response.status_code}, body={error_text}")
                    raise Exception(f"Tavily API error: {response.status_code}")

                data = response.json()
                logger.debug(f"Tavily response: {len(data.get('results', []))} results")

                results = [
                    TavilySearchResult(
                        title=r.get("title", ""),
                        url=r.get("url", ""),
                        content=r.get("content", ""),
                        score=r.get("score", 0.0),
                        raw_content=r.get("raw_content"),
                    )
                    for r in data.get("results", [])
                ]

                return TavilySearchResponse(
                    query=data.get("query", query),
                    answer=data.get("answer"),
                    results=results,
                    response_time=data.get("response_time", 0.0),
                )

            except httpx.TimeoutException:
                logger.error("Tavily search request timeout")
                raise Exception("Search request timeout")
            except httpx.RequestError as e:
                logger.error(f"Tavily search request error: {e}")
                raise Exception(f"Search request failed: {e}")


async def web_search(
    query: str,
    search_depth: Literal["basic", "advanced"] = "basic",
    topic: Literal["general", "news", "finance"] = "general",
    max_results: int = 5,
) -> TavilySearchResponse:
    """
    Convenience function for one-shot web search.

    Args:
        query: Search query string
        search_depth: Search depth level
        topic: Search category
        max_results: Number of results

    Returns:
        TavilySearchResponse with search results
    """
    service = TavilySearchService()
    return await service.search(
        query=query,
        search_depth=search_depth,
        topic=topic,
        max_results=max_results,
    )
