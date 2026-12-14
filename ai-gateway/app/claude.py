"""The one place the gateway calls Claude (Anthropic Python SDK). Tests use a fake with the same
complete() method.

- Structured output: the reply must match a JSON schema (output_config.format); the caller still
  validates it with pydantic.
- Claude Opus 5.5 always thinks adaptively; effort is set explicitly (its default is medium).
- Server-side refusal fallback is on (fallbacks="default"): if the model declines, the API re-runs the
  request on a fallback model inside the same call. The model that answered is returned.
- The API key is never logged or put in an error message.
"""
import os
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


class ClaudeClient:
    def __init__(self, max_retries: int = 1):
        if not os.environ.get("ANTHROPIC_API_KEY", "").strip():
            raise ClaudeError("ANTHROPIC_API_KEY is not set, so the gateway can't call Claude.")
        self._client = anthropic.Anthropic(max_retries=max_retries)

    def complete(self, *, model: str, system: str, user: str, schema: dict, effort: str = "medium") -> ClaudeReply:
        try:
            response = self._client.beta.messages.create(
                model=model,
                max_tokens=MAX_TOKENS,
                betas=[FALLBACK_BETA],
                fallbacks="default",
                system=system,
                messages=[{"role": "user", "content": user}],
                output_config={"effort": effort, "format": {"type": "json_schema", "schema": schema}},
            )
        except anthropic.AuthenticationError as exc:
            raise ClaudeError("Claude API: authentication failed (check ANTHROPIC_API_KEY).") from exc
        except anthropic.RateLimitError as exc:
            raise ClaudeError("Claude API: rate limited after retries; try again later.") from exc
        except anthropic.APIStatusError as exc:
            raise ClaudeError(f"Claude API error {exc.status_code}: {exc.message}") from exc
        except anthropic.APIConnectionError as exc:
            raise ClaudeError(f"Claude API not reachable ({type(exc).__name__}).") from exc
        text = "".join(b.text for b in response.content if b.type == "text")
        usage = response.usage
        return ClaudeReply(text=text, model=response.model, stop_reason=response.stop_reason,
                           input_tokens=getattr(usage, "input_tokens", None),
                           output_tokens=getattr(usage, "output_tokens", None))
