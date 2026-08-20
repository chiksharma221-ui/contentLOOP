"""
llm.py
------
Single point of construction for the Gemini chat model. Every node in
nodes.py gets its LLM handle from `get_llm()` rather than constructing
`ChatGoogleGenerativeAI` directly, so model/temperature/timeout policy
lives in exactly one place.
"""

from __future__ import annotations

import os
from functools import lru_cache

from dotenv import load_dotenv
from langchain_google_genai import ChatGoogleGenerativeAI

load_dotenv()

# gemini-2.5-flash is still technically active but no longer granted to
# newly-created API keys (confirmed against a real key during Phase 3
# testing: 404 NOT_FOUND, "no longer available to new users"). Defaulting
# to gemini-3.6-flash instead -- verified current GA release as of
# writing. If your key *does* have 2.5-flash access, override via
# GEMINI_MODEL in .env; don't hardcode a model your key can't reach.
DEFAULT_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.6-flash")

# Fail fast at import time if the key is missing rather than surfacing a
# confusing 401 deep inside a node's LLM call.
if not os.environ.get("GOOGLE_API_KEY"):
    raise RuntimeError(
        "GOOGLE_API_KEY is not set. Copy .env.example to .env and fill it "
        "in, or export it in your shell before running the pipeline."
    )


@lru_cache(maxsize=None)
def get_llm(
    *,
    model: str = DEFAULT_MODEL,
    temperature: float = 0.4,
    max_retries: int = 2,
    timeout: float = 60.0,
) -> ChatGoogleGenerativeAI:
    """Return a cached `ChatGoogleGenerativeAI` instance for the given config.

    Cached (keyed on the call's kwargs) rather than constructed fresh per
    node invocation -- avoids re-paying client setup cost on every one of
    potentially dozens of node calls across revision cycles. `max_retries`
    is the LangChain client's own retry-on-transient-error count (network
    blips, 429s); it is independent of `MAX_REVISIONS`, which governs
    content-quality revisions, not infra retries.

    Different nodes may want different temperatures (e.g. the Fact
    Checker should run colder than the Writer) -- pass `temperature`
    explicitly rather than relying on the default when that matters.
    """
    return ChatGoogleGenerativeAI(
        model=model,
        temperature=temperature,
        max_retries=max_retries,
        timeout=timeout,
    )
