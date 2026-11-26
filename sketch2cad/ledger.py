"""Local spending ledger and balance estimate.

The Anthropic API has no endpoint that returns the prepaid credit balance for a
normal API key. So the balance works like a fuel gauge: the user enters the
balance shown in the Console once, every run's cost is logged here, and the
estimate is that balance minus everything spent since.

Runs made outside this app (or in Claude Code) are not seen here, so re-enter
the balance from the Console now and then.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

DEFAULT_PATH = Path(__file__).resolve().parent.parent / "usage" / "ledger.json"
CONSOLE_URL = "https://platform.claude.com"  # balance is under Settings -> Billing


@dataclass
class BalanceEstimate:
    known: bool  # False until the user has entered a balance
    start_usd: float = 0.0
    set_at: str = ""
    spent_since_usd: float = 0.0
    runs_since: int = 0

    @property
    def remaining_usd(self) -> float:
        return self.start_usd - self.spent_since_usd


class Ledger:
    def __init__(self, path: Path = DEFAULT_PATH):
        self.path = path

    def _load(self) -> dict:
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            return {"balance": None, "runs": []}

    def _save(self, data: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(data, indent=2), encoding="utf-8")

    def set_balance(self, amount_usd: float) -> None:
        data = self._load()
        data["balance"] = {"usd": round(amount_usd, 4), "set_at": datetime.now().isoformat(timespec="seconds")}
        self._save(data)

    def record(self, kind: str, model: str, cost_usd: float, input_tokens: int, output_tokens: int, calls: int, note: str = "") -> None:
        data = self._load()
        data["runs"].append(
            {
                "at": datetime.now().isoformat(timespec="seconds"),
                "kind": kind,
                "model": model,
                "cost_usd": round(cost_usd, 6),
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "model_calls": calls,
                "note": note[:80],
            }
        )
        self._save(data)

    def record_result(self, result, kind: str, note: str = "") -> None:
        """Log a GenerationResult (also failed ones - their tokens were still paid for)."""
        if result.usages:
            self.record(kind, result.requested_model, result.cost_usd, result.input_tokens,
                        result.output_tokens, result.model_calls, note)

    def estimate(self) -> BalanceEstimate:
        data = self._load()
        bal = data.get("balance")
        if not bal:
            return BalanceEstimate(known=False)
        since = [r for r in data["runs"] if r["at"] >= bal["set_at"]]
        return BalanceEstimate(
            known=True,
            start_usd=bal["usd"],
            set_at=bal["set_at"],
            spent_since_usd=sum(r["cost_usd"] for r in since),
            runs_since=len(since),
        )

    def total_spent(self) -> float:
        return sum(r["cost_usd"] for r in self._load()["runs"])
