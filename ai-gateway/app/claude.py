"""The one place the gateway calls Claude (Anthropic Python SDK). Tests use fakes with the same
complete() (one-shot, schedule review) and create() (one step of a tool-use loop, assistant) methods.

- Structured output: the reply must match a JSON schema (output_config.format); the caller still
  validates it with pydantic.
- Claude Opus 5.5 always thinks adaptively; effort is set explicitly (its default is medium).
- Server-side refusal fallback is on (fallbacks="default"): if the model declines, the API re-runs the
  request on a fallback model inside the same call. The model that answered is returned.
- The API key is never logged or put in an error message.
"""
import os
from contextlib import contextmanager
from dataclasses import dataclass

import anthropic

MAX_TOKENS = 16000
FALLBACK_BETA = "server-side-fallback-2026-07-01"


class ClaudeError(Exception):
    """The call failed. The message is safe to store and show."""


@dataclass(frozen=True)
class ClaudeReply:
    text: str
    model: str
    stop_reason: str | None
    input_tokens: int | None
    output_tokens: int | None


@dataclass(frozen=True)
class ClaudeTurn:
    """One response in a tool-use loop. `content` goes back to the API unchanged (thinking blocks
    included); `blocks` is the same content as plain dicts for the gateway to read:
    {"type": "text", "text"}, {"type": "tool_use", "id", "name", "input"} or {"type": <other>}."""
    content: list
    blocks: list[dict]
    model: str
    stop_reason: str | None
    input_tokens: int | None            # all input: uncached + cache writes + cache reads
    output_tokens: int | None
    cache_creation_input_tokens: int = 0
    cache_read_input_tokens: int = 0


def _plain(block) -> dict:
    if block.type == "text":
        return {"type": "text", "text": block.text}
    if block.type == "tool_use":
        return {"type": "tool_use", "id": block.id, "name": block.name, "input": block.input}
    return {"type": block.type}


@contextmanager
def _api_errors():
    try:
        yield
    except anthropic.AuthenticationError as exc:
        raise ClaudeError("Claude API: authentication failed (check ANTHROPIC_API_KEY).") from exc
    except anthropic.RateLimitError as exc:
        raise ClaudeError("Claude API: rate limited after retries; try again later.") from exc
    except anthropic.APIStatusError as exc:
        raise ClaudeError(f"Claude API error {exc.status_code}: {exc.message}") from exc
    except anthropic.APIConnectionError as exc:
        raise ClaudeError(f"Claude API not reachable ({type(exc).__name__}).") from exc


class ClaudeClient:
    def __init__(self, max_retries: int = 1):
        if not os.environ.get("ANTHROPIC_API_KEY", "").strip():
            raise ClaudeError("ANTHROPIC_API_KEY is not set, so the gateway can't call Claude.")
        self._client = anthropic.Anthropic(max_retries=max_retries)

    def complete(self, *, model: str, system: str, user: str, schema: dict, effort: str = "medium") -> ClaudeReply:
        with _api_errors():
            response = self._client.beta.messages.create(
                model=model,
                max_tokens=MAX_TOKENS,
                betas=[FALLBACK_BETA],
                fallbacks="default",
                system=system,
                messages=[{"role": "user", "content": user}],
                output_config={"effort": effort, "format": {"type": "json_schema", "schema": schema}},
            )
        text = "".join(b.text for b in response.content if b.type == "text")
        usage = response.usage
        return ClaudeReply(text=text, model=response.model, stop_reason=response.stop_reason,
                           input_tokens=getattr(usage, "input_tokens", None),
                           output_tokens=getattr(usage, "output_tokens", None))

    def create(self, *, model: str, system: str, messages: list, tools: list[dict], schema: dict,
               effort: str = "medium") -> ClaudeTurn:
        """One request of a tool-use loop. The final answer must match `schema`; tool calls come back as
        tool_use blocks (stop_reason 'tool_use'). Automatic prompt caching covers the growing conversation."""
        with _api_errors():
            response = self._client.beta.messages.create(
                model=model,
                max_tokens=MAX_TOKENS,
                betas=[FALLBACK_BETA],
                fallbacks="default",
                cache_control={"type": "ephemeral"},
                system=system,
                messages=messages,
                tools=tools,
                output_config={"effort": effort, "format": {"type": "json_schema", "schema": schema}},
            )
        usage = response.usage
        written = getattr(usage, "cache_creation_input_tokens", None) or 0
        read = getattr(usage, "cache_read_input_tokens", None) or 0
        return ClaudeTurn(content=list(response.content), blocks=[_plain(b) for b in response.content],
                          model=response.model, stop_reason=response.stop_reason,
                          input_tokens=(getattr(usage, "input_tokens", None) or 0) + written + read,
                          output_tokens=getattr(usage, "output_tokens", None),
                          cache_creation_input_tokens=written, cache_read_input_tokens=read)
