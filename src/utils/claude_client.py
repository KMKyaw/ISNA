"""Claude API access layer: one budget ledger, a hard spending cap, usage logs, kill switch.

Every Claude call in the project goes through ``ClaudeGate.create``:

* Kill switch: refuses if the env var ``CLAUDE_KILL=1`` is set or the file
  ``outputs/CLAUDE_KILL`` exists.
* Hard cap: before a call, the *worst case* cost of that call
  (estimated input tokens + the full ``max_tokens`` at the output price) is
  added to what has been spent; if that would pass the cap, the call is refused.
  A per-run cap works the same way on top of the global one.
* After a call, the real ``response.usage`` is priced and appended to
  ``outputs/claude_ledger.json`` and ``outputs/claude_usage.jsonl`` together with
  the request id, so spend can be matched against the Claude Console usage page.

Credentials: the zero-argument ``Anthropic()`` client picks up ``ant auth login``
(or ``ANTHROPIC_API_KEY``). Nothing here reads, prints or stores a key.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

from config import settings

MODEL = os.getenv("CLAUDE_MODEL", "claude-opus-5-5")
# USD per token (Claude Opus 5.5: $4 / $20 per MTok; cache reads $0.20; 5-minute cache writes 1.25x input)
PRICE = {"input": 4e-6, "output": 20e-6, "cache_read": 0.2e-6, "cache_write": 5e-6}
FALLBACK_BETA = "server-side-fallback-2026-07-01"
LEDGER = settings.OUTPUTS / "claude_ledger.json"
USAGE_LOG = settings.OUTPUTS / "claude_usage.jsonl"
KILL_FILE = settings.OUTPUTS / "CLAUDE_KILL"
GLOBAL_CAP_USD = float(os.getenv("CLAUDE_BUDGET_USD", "50.0"))   # user-set cap ($50), 2026-12-11


class ClaudeBudgetExceeded(RuntimeError):
    pass


class ClaudeKilled(RuntimeError):
    pass


def price(usage) -> float:
    g = lambda k: getattr(usage, k, 0) or 0  # noqa: E731
    return (g("input_tokens") * PRICE["input"] + g("output_tokens") * PRICE["output"]
            + g("cache_read_input_tokens") * PRICE["cache_read"]
            + g("cache_creation_input_tokens") * PRICE["cache_write"])


def ledger() -> dict:
    if LEDGER.exists():
        return json.loads(LEDGER.read_text())
    return {"cap_usd": GLOBAL_CAP_USD, "spent_usd": 0.0, "calls": 0, "entries": []}


class ClaudeGate:
    """Budgeted Claude client for one agent run."""

    def __init__(self, agent: str, run_cap_usd: float, client=None):
        self.agent = agent
        self.run_cap = run_cap_usd
        self.run_spent = 0.0
        self.calls = 0
        self.tokens = {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0}
        self._client = client

    def client(self):
        if self._client is None:
            import anthropic
            self._client = anthropic.Anthropic(max_retries=2, timeout=120)
        return self._client

    @staticmethod
    def killed() -> bool:
        return os.getenv("CLAUDE_KILL") == "1" or KILL_FILE.exists()

    def create(self, *, purpose: str, max_tokens: int, effort: str = "low", **kw):
        if self.killed():
            raise ClaudeKilled("Claude calls disabled by kill switch (CLAUDE_KILL=1 or outputs/CLAUDE_KILL)")
        est_in = len(json.dumps(kw, default=str)) // 3 + 500            # generous token estimate
        worst = est_in * PRICE["input"] + max_tokens * PRICE["output"]
        led = ledger()
        if led["spent_usd"] + worst > GLOBAL_CAP_USD:
            raise ClaudeBudgetExceeded(f"global Claude cap ${GLOBAL_CAP_USD:.2f}: spent ${led['spent_usd']:.4f}, "
                                       f"this call could cost up to ${worst:.4f}")
        if self.run_spent + worst > self.run_cap:
            raise ClaudeBudgetExceeded(f"{self.agent} run cap ${self.run_cap:.2f}: spent ${self.run_spent:.4f}, "
                                       f"next call could cost up to ${worst:.4f}")
        t0 = time.time()
        resp = self.client().beta.messages.create(
            model=MODEL, max_tokens=max_tokens, output_config={"effort": effort, **kw.pop("output_config", {})},
            betas=[FALLBACK_BETA], fallbacks="default", **kw)
        cost = price(resp.usage)
        self.calls += 1
        self.run_spent += cost
        u = resp.usage
        for k, attr in (("input", "input_tokens"), ("output", "output_tokens"),
                        ("cache_read", "cache_read_input_tokens"), ("cache_write", "cache_creation_input_tokens")):
            self.tokens[k] += getattr(u, attr, 0) or 0
        rec = {"ts": round(time.time(), 3), "agent": self.agent, "purpose": purpose, "model": resp.model,
               "request_id": getattr(resp, "_request_id", None), "stop_reason": resp.stop_reason,
               "input_tokens": u.input_tokens, "output_tokens": u.output_tokens,
               "cache_read_input_tokens": getattr(u, "cache_read_input_tokens", 0) or 0,
               "cache_creation_input_tokens": getattr(u, "cache_creation_input_tokens", 0) or 0,
               "cost_usd": round(cost, 6), "worst_case_checked_usd": round(worst, 5),
               "latency_s": round(time.time() - t0, 2)}
        led = ledger()
        led["spent_usd"] = round(led["spent_usd"] + cost, 6)
        led["calls"] += 1
        led["cap_usd"] = GLOBAL_CAP_USD
        led["entries"].append(rec)
        LEDGER.parent.mkdir(parents=True, exist_ok=True)
        LEDGER.write_text(json.dumps(led, indent=1))
        with USAGE_LOG.open("a") as f:
            f.write(json.dumps(rec) + "\n")
        return resp


def text_of(resp) -> str:
    return "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")
