"""Token prices and cost calculation.

Prices are USD per 1 million tokens (Anthropic list prices, Nov 2026). Check
https://platform.claude.com/docs/en/about-claude/pricing when they change.
Cache writes cost 1.25x the input price (5-minute cache).
"""

from __future__ import annotations

from dataclasses import dataclass

from .providers.base import Usage


@dataclass(frozen=True)
class Price:
    input: float
    output: float
    cache_read: float

    @property
    def cache_write(self) -> float:
        return self.input * 1.25


PRICES: dict[str, Price] = {
    "claude-opus-5-5": Price(4.00, 20.00, 0.20),
    "claude-sonnet-5-5": Price(2.00, 10.00, 0.10),
    "claude-haiku-5-5": Price(0.10, 0.50, 0.01),  # prompts up to 100K tokens
    # Possible refusal-fallback targets
    "claude-opus-5": Price(5.00, 25.00, 0.50),
    "claude-opus-4-8": Price(5.00, 25.00, 0.50),
    "claude-sonnet-5": Price(2.00, 10.00, 0.20),
}


def cost_usd(usage: Usage, fallback_model: str | None = None) -> float:
    """Cost of one call. Unknown models are priced like `fallback_model`."""
    price = PRICES.get(usage.model) or PRICES.get(fallback_model or "")
    if price is None:
        return 0.0
    if usage.model == "claude-haiku-5-5" and usage.total_input > 100_000:
        price = Price(0.50, 2.50, 0.05)
    return (
        usage.input_tokens * price.input
        + usage.output_tokens * price.output
        + usage.cache_write_tokens * price.cache_write
        + usage.cache_read_tokens * price.cache_read
    ) / 1_000_000
