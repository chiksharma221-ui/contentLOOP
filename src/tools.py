"""
tools.py
--------
The Researcher's only external capability: web search. Implemented as a
single `@tool`-decorated function so it can be bound directly to the
Gemini chat model via `.bind_tools([web_search])` -- no LangChain agent
executor, just a plain tool-calling loop in `nodes.py`.

Provider selection is automatic: Tavily (LLM-optimized, structured
results) if `TAVILY_API_KEY` is set, else `duckduckgo-search` (no key
required) as a free fallback. This means the pipeline runs out of the box
with zero search-provider setup, and upgrades transparently once a Tavily
key is added.
"""

from __future__ import annotations

import os

from dotenv import load_dotenv
from langchain_core.tools import tool

load_dotenv()

_MAX_RESULTS = 5


def _search_tavily(query: str) -> str:
    from tavily import TavilyClient

    client = TavilyClient(api_key=os.environ["TAVILY_API_KEY"])
    response = client.search(query=query, max_results=_MAX_RESULTS, search_depth="advanced")
    results = response.get("results", [])
    if not results:
        return f"No Tavily results for query: {query!r}"
    return "\n\n".join(
        f"[{i}] {r.get('title', 'untitled')}\n{r.get('url', '')}\n{r.get('content', '')}"
        for i, r in enumerate(results, start=1)
    )


def _search_duckduckgo(query: str) -> str:
    from duckduckgo_search import DDGS

    with DDGS() as ddgs:
        results = list(ddgs.text(query, max_results=_MAX_RESULTS))
    if not results:
        return f"No DuckDuckGo results for query: {query!r}"
    return "\n\n".join(
        f"[{i}] {r.get('title', 'untitled')}\n{r.get('href', '')}\n{r.get('body', '')}"
        for i, r in enumerate(results, start=1)
    )


@tool
def web_search(query: str) -> str:
    """Search the web for current information on a query and return the
    top results as titled, URL-attributed text snippets. Use this to
    gather facts, statistics, and context before writing -- do not rely
    on unstated prior knowledge for anything time-sensitive or specific.
    """
    provider = "tavily" if os.environ.get("TAVILY_API_KEY") else "duckduckgo"
    try:
        if provider == "tavily":
            return _search_tavily(query)
        return _search_duckduckgo(query)
    except Exception as exc:  # noqa: BLE001 - deliberately broad: a dead
        # search provider must degrade the research node, not crash the
        # graph. The Researcher (nodes.py) treats this string as tool
        # output like any other and can decide how to proceed with
        # partial/no results.
        return f"web_search error via {provider}: {type(exc).__name__}: {exc}"
