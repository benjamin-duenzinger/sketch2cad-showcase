"""Claude implementation of ModelProvider (Anthropic Python SDK)."""

from __future__ import annotations

import base64

import anthropic

from .base import Completion, Message, ModelProvider, ProviderError, Usage

# Models that support the server-side refusal fallback. If the model declines
# a request, the API re-runs it on a fallback model inside the same call.
_FALLBACK_MODELS = {"claude-opus-5-5", "claude-sonnet-5-5"}


class AnthropicProvider(ModelProvider):
    def __init__(self, model: str = "claude-opus-5-5", effort: str = "high", max_tokens: int = 32000):
        self.model = model
        self.effort = effort
        self.max_tokens = max_tokens
        self.name = f"anthropic:{model}"
        # Reads ANTHROPIC_API_KEY from the environment (loaded from .env).
        self.client = anthropic.Anthropic()

    def _to_api(self, msg: Message) -> dict:
        content = [
            {
                "type": "document",
                "title": doc.name or "attachment.pdf",
                "source": {
                    "type": "base64",
                    "media_type": doc.media_type,
                    "data": base64.standard_b64encode(doc.data).decode("utf-8"),
                },
            }
            for doc in msg.documents
        ]
        content += [
            {
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": img.media_type,
                    "data": base64.standard_b64encode(img.data).decode("utf-8"),
                },
            }
            for img in msg.images
        ]
        content.append({"type": "text", "text": msg.text})
        return {"role": msg.role, "content": content}

    def complete(self, system: str, messages: list[Message]) -> Completion:
        kwargs = dict(
            model=self.model,
            max_tokens=self.max_tokens,
            system=system,
            messages=[self._to_api(m) for m in messages],
            output_config={"effort": self.effort},
            # Cache the conversation so far: fix and review rounds resend the
            # same history (including images), which then costs ~10% of the input price.
            cache_control={"type": "ephemeral"},
        )
        if self.model in _FALLBACK_MODELS:
            kwargs["betas"] = ["server-side-fallback-2026-07-01"]
            kwargs["fallbacks"] = "default"

        try:
            # Streaming avoids HTTP timeouts on long generations.
            with self.client.beta.messages.stream(**kwargs) as stream:
                response = stream.get_final_message()
        except anthropic.AuthenticationError as e:
            raise ProviderError("Invalid API key - check ANTHROPIC_API_KEY in .env") from e
        except anthropic.RateLimitError as e:
            raise ProviderError("Rate limited by the API - wait a moment and retry") from e
        except anthropic.APIStatusError as e:
            raise ProviderError(f"API error {e.status_code}: {e.message}") from e
        except anthropic.APIConnectionError as e:
            raise ProviderError("Could not reach the Anthropic API - check your connection") from e

        if response.stop_reason == "refusal":
            raise ProviderError("The model declined this request")
        if response.stop_reason == "max_tokens":
            raise ProviderError("The model ran out of output tokens before finishing")

        u = response.usage
        usage = Usage(
            model=response.model,  # may differ from self.model if a fallback answered
            input_tokens=u.input_tokens or 0,
            output_tokens=u.output_tokens or 0,
            cache_write_tokens=getattr(u, "cache_creation_input_tokens", 0) or 0,
            cache_read_tokens=getattr(u, "cache_read_input_tokens", 0) or 0,
        )
        text = "".join(b.text for b in response.content if b.type == "text")
        return Completion(text=text, usage=usage)
