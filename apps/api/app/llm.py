"""The only module that talks to an LLM. Everything else calls `structured()`.

Claude API now (official `anthropic` SDK, async client). Moving to Amazon Bedrock later is
a change to this file only: build `AnthropicBedrockMantle(aws_region=...)` in `_client()`,
prefix model ids with "anthropic.", and drop `fallbacks` (not offered on Bedrock; the SDK's
BetaRefusalFallbackMiddleware does the same job there).

What every call does:
- `system` = the stable prompt (rubric + resume), sent with `cache_control` so repeat calls
  read it from the prompt cache (about 0.05x the input price on Claude Opus 5.5).
- Structured output: `output_format=<pydantic model>`; the SDK validates the JSON.
- Refusal fallback: `fallbacks="default"` (beta server-side-fallback-2026-07-01). If a
  safety classifier declines, the API re-runs the request on its recommended model.
- Thinking is always on for Claude Opus 5.5; `effort` sets how much (default medium).
"""

from __future__ import annotations

from dataclasses import dataclass, field

import anthropic
from pydantic import BaseModel

from app.config import get_settings

FALLBACK_BETA = "server-side-fallback-2026-07-01"
# USD per 1M tokens: (input, output, cache read, cache write 5 min). List prices,
# checked 2026-12-19; used only for the cost estimate shown in the app.
PRICES = {
    "claude-opus-5-5": (4.00, 20.00, 0.20, 5.00),
    "claude-sonnet-5-5": (2.00, 10.00, 0.10, 2.50),
    "claude-haiku-5-5": (0.10, 0.50, 0.01, 0.125),
}


class LlmError(Exception):
    """A call failed in a way the caller should report (not retry in a loop)."""


class LlmNotConfigured(LlmError):
    pass


class LlmRefused(LlmError):
    pass


class LlmRateLimited(LlmError):
    """Still rate limited after the SDK's own retries: stop this run, try later."""


@dataclass
class LlmResult[M: BaseModel]:
    data: M
    model: str  # the model that answered (differs from the request if a fallback ran)
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    request_id: str | None = None
    extra: dict = field(default_factory=dict)

    @property
    def cost_usd(self) -> float | None:
        p = PRICES.get(self.model)
        if not p:
            return None
        return round((self.input_tokens * p[0] + self.output_tokens * p[1]
                      + self.cache_read_tokens * p[2] + self.cache_write_tokens * p[3]) / 1e6, 5)


def configured() -> bool:
    return bool(get_settings().ANTHROPIC_API_KEY)


_client_cache: anthropic.AsyncAnthropic | None = None


def _client() -> anthropic.AsyncAnthropic:
    global _client_cache
    key = get_settings().ANTHROPIC_API_KEY
    if not key:
        raise LlmNotConfigured("No ANTHROPIC_API_KEY in .env: Claude scoring is off.")
    if _client_cache is None:
        _client_cache = anthropic.AsyncAnthropic(api_key=key, timeout=120.0, max_retries=3)
    return _client_cache


def reset_client() -> None:
    """Celery runs each task in its own event loop; a client is bound to the loop it ran on."""
    global _client_cache
    _client_cache = None


async def structured[T: BaseModel](
    *, system: str, user: str, schema: type[T], model: str | None = None,
    effort: str | None = None, max_tokens: int = 16000,
) -> LlmResult[T]:
    s = get_settings()
    model = model or s.LLM_MODEL
    try:
        resp = await _client().beta.messages.parse(
            model=model,
            max_tokens=max_tokens,
            system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": user}],
            output_config={"effort": effort or s.LLM_EFFORT},
            output_format=schema,
            betas=[FALLBACK_BETA],
            fallbacks="default",
        )
    except anthropic.RateLimitError as e:
        raise LlmRateLimited(f"rate limited by the Claude API: {e.message}") from e
    except anthropic.AuthenticationError as e:
        raise LlmNotConfigured("ANTHROPIC_API_KEY was rejected. Check the key in .env.") from e
    except anthropic.BadRequestError as e:
        raise LlmError(f"bad request: {e.message}") from e
    except anthropic.APIStatusError as e:
        raise LlmError(f"Claude API error {e.status_code}: {e.message}") from e
    except anthropic.APIConnectionError as e:
        raise LlmError("could not reach the Claude API (network)") from e

    if resp.stop_reason == "refusal":
        cat = getattr(resp.stop_details, "category", None) if resp.stop_details else None
        raise LlmRefused(f"Claude declined this request (category: {cat or 'none'})")
    if resp.stop_reason == "max_tokens":
        raise LlmError("answer was cut off (max_tokens)")
    data = resp.parsed_output
    if data is None:
        raise LlmError("no structured answer in the response")
    u = resp.usage
    return LlmResult(
        data=data,
        model=resp.model,
        input_tokens=u.input_tokens or 0,
        output_tokens=u.output_tokens or 0,
        cache_read_tokens=u.cache_read_input_tokens or 0,
        cache_write_tokens=u.cache_creation_input_tokens or 0,
        request_id=getattr(resp, "_request_id", None),
        extra={"fallback": resp.model != model},
    )
