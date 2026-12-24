"""What an AI costs."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Prices:
    """US dollars per million tokens."""

    read: float
    write: float
    cached: float | None = None

    def of(self, usage: Mapping[str, Any]) -> float:
        """Understands the token counts of every API. Storing in a cache costs 25% extra."""
        cached_price = self.read if self.cached is None else self.cached
        if not usage.keys() & {"prompt_tokens", "input_tokens"}:  # Only a total, so assume the worst.
            total: float = (usage.get("total_tokens") or 0) * max(self.read, self.write)
            return total / 1e6
        stored = usage.get("cache_creation_input_tokens") or 0
        if "prompt_tokens" in usage:  # Here the total includes what was cached.
            cached = (usage.get("prompt_tokens_details") or {}).get("cached_tokens") or 0
            fresh, written = usage["prompt_tokens"] - cached, usage.get("completion_tokens", 0)
        elif "input_tokens_details" in usage:  # The same, in the Responses API.
            cached = (usage["input_tokens_details"] or {}).get("cached_tokens") or 0
            fresh, written = usage["input_tokens"] - cached, usage.get("output_tokens", 0)
        else:
            cached = usage.get("cache_read_input_tokens") or 0
            fresh, written = usage.get("input_tokens", 0), usage.get("output_tokens", 0)
        dollars: float = (
            (fresh + 1.25 * stored) * self.read + cached * cached_price + written * self.write
        )
        return dollars / 1e6
