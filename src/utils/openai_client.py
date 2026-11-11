"""OpenAI access layer: model discovery, billable-call gate, budget ledger, retries.

All billable requests go through ``BillingGate.charge`` which refuses to run
unless billable calls were explicitly allowed for this run and the
persisted session budget is not exhausted.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from config import settings

LEDGER = settings.OUTPUTS / "billing_ledger.json"

# Conservative USD estimates used for the *budget gate* (actual billing is
# whatever OpenAI charges; token usage reported by the API is logged too).
EST_COST = {
    "planner_call": 0.02,
    "image:gpt-image-1-mini:medium": 0.015,
    "image:gpt-image-1-mini:low": 0.006,
    "image:gpt-image-1:medium": 0.05,
    "image:gpt-image-1:low": 0.015,
    "image:gpt-image-1.5:medium": 0.06,
    "image:default": 0.08,
}


class BudgetExceeded(RuntimeError):
    pass


class BillableNotAllowed(RuntimeError):
    pass


class BillingGate:
    def __init__(self, allow: bool, budget_usd: float, max_images: int):
        self.allow = allow
        self.budget = budget_usd
        self.max_images = max_images

    def _load(self) -> dict:
        if LEDGER.exists():
            return json.loads(LEDGER.read_text())
        return {"entries": [], "est_total_usd": 0.0, "images": 0}

    def charge(self, kind: str, est_usd: float, detail: dict) -> None:
        if not self.allow:
            raise BillableNotAllowed(
                f"billable call '{kind}' blocked: run with --allow-billable (user authorization)")
        led = self._load()
        if led["est_total_usd"] + est_usd > self.budget:
            raise BudgetExceeded(f"budget ${self.budget:.2f} would be exceeded "
                                 f"(spent est. ${led['est_total_usd']:.3f})")
        if kind.startswith("image") and led["images"] + 1 > self.max_images:
            raise BudgetExceeded(f"image cap {self.max_images} reached")
        led["entries"].append({"ts": time.time(), "kind": kind, "est_usd": est_usd, **detail})
        led["est_total_usd"] = round(led["est_total_usd"] + est_usd, 4)
        if kind.startswith("image"):
            led["images"] += 1
        LEDGER.parent.mkdir(parents=True, exist_ok=True)
        LEDGER.write_text(json.dumps(led, indent=2))

    def record_usage(self, usage: dict) -> None:
        led = self._load()
        if led["entries"]:
            led["entries"][-1]["usage"] = usage
            LEDGER.write_text(json.dumps(led, indent=2))


_client = None
_models_cache: list[str] | None = None


def client():
    global _client
    if _client is None:
        if not settings.OPENAI_API_KEY:
            raise RuntimeError("OPENAI_API_KEY not set (.env)")
        from openai import OpenAI
        _client = OpenAI(api_key=settings.OPENAI_API_KEY, max_retries=3, timeout=180)
    return _client


def available_models() -> list[str]:
    """Free endpoint: list model ids visible to this key (cached on disk)."""
    global _models_cache
    cache = settings.OUTPUTS / "openai_models.json"
    if _models_cache is None:
        if cache.exists() and time.time() - cache.stat().st_mtime < 86400:
            _models_cache = json.loads(cache.read_text())
        else:
            _models_cache = sorted(m.id for m in client().models.list())
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_text(json.dumps(_models_cache))
    return _models_cache


def pick_model(candidates: list[str]) -> str:
    avail = set(available_models())
    for c in candidates:
        if c in avail:
            return c
    raise RuntimeError(f"none of {candidates} available to this API key")


def with_retries(fn, attempts: int = 3, base_delay: float = 2.0):
    """Bounded retry for transient errors (rate limit / 5xx / timeouts)."""
    from openai import APIConnectionError, APITimeoutError, RateLimitError, InternalServerError
    last = None
    for i in range(attempts):
        try:
            return fn()
        except (RateLimitError, APIConnectionError, APITimeoutError, InternalServerError) as e:
            last = e
            time.sleep(base_delay * (2 ** i))
    raise last
