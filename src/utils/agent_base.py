"""Minimal agent harness: role, typed I/O, tool permissions, limits, logging.

Each agent declares:
  * ``name`` / ``role``         - what it is responsible for
  * ``uses_llm``                - whether it performs genuine LLM reasoning
  * ``allowed_tools``           - the only tools it may invoke through ``self.tool``
  * ``max_attempts`` / ``timeout_s`` - execution limits enforced by ``execute``

The orchestrator calls ``agent.execute(payload)``; the agent implements ``run``.
Every attempt, tool call, error and fallback is appended to the run log.
"""
from __future__ import annotations

import json
import time
import traceback
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any, Callable

from src.utils.safety import SafetyBlocked


class ToolPermissionError(RuntimeError):
    pass


class AgentFailure(RuntimeError):
    pass


class RunLogger:
    """Append-only JSONL log shared by all agents in one pipeline run."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def log(self, agent: str, event: str, **data: Any) -> None:
        rec = {"ts": round(time.time(), 3), "agent": agent, "event": event, **data}
        with self.path.open("a") as f:
            f.write(json.dumps(rec, default=str) + "\n")
        brief = {k: v for k, v in data.items() if k in ("status", "msg", "tool", "error", "fallback")}
        print(f"[{agent}] {event} {json.dumps(brief, default=str)[:300]}")


@dataclass
class AgentResult:
    agent: str
    status: str                      # success | degraded | failed | blocked | skipped
    output: Any = None
    errors: list[str] = field(default_factory=list)
    fallbacks: list[str] = field(default_factory=list)
    attempts: int = 0
    duration_s: float = 0.0
    tool_calls: list[dict] = field(default_factory=list)
    metrics: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        d = asdict(self)
        if hasattr(self.output, "model_dump"):
            d["output"] = self.output.model_dump(mode="json")
        return d


class Agent:
    name: str = "agent"
    role: str = ""
    uses_llm: bool = False
    allowed_tools: frozenset[str] = frozenset()
    max_attempts: int = 1
    timeout_s: float = 600.0

    def __init__(self, logger: RunLogger, tools: dict[str, Callable] | None = None):
        self.logger = logger
        self._tools = tools or {}
        self._calls: list[dict] = []
        self._fallbacks: list[str] = []
        self._errors: list[str] = []
        self._metrics: dict = {}

    # ---- tool gateway ---------------------------------------------------
    def tool(self, name: str, *args, **kwargs):
        if name not in self.allowed_tools:
            self.logger.log(self.name, "tool_denied", tool=name)
            raise ToolPermissionError(f"{self.name} is not permitted to use tool '{name}'")
        if name not in self._tools:
            raise ToolPermissionError(f"tool '{name}' is not registered")
        t0 = time.time()
        ok = True
        try:
            return self._tools[name](*args, **kwargs)
        except Exception:
            ok = False
            raise
        finally:
            rec = {"tool": name, "ok": ok, "duration_s": round(time.time() - t0, 3)}
            self._calls.append(rec)
            self.logger.log(self.name, "tool_call", **rec)

    def fallback(self, msg: str) -> None:
        self._fallbacks.append(msg)
        self.logger.log(self.name, "fallback", fallback=msg)

    def error(self, msg: str) -> None:
        self._errors.append(msg)
        self.logger.log(self.name, "error", error=msg)

    def metric(self, key: str, value: Any) -> None:
        self._metrics[key] = value

    # ---- execution ------------------------------------------------------
    def run(self, payload: Any) -> Any:  # pragma: no cover - abstract
        raise NotImplementedError

    def execute(self, payload: Any) -> AgentResult:
        self.logger.log(self.name, "start", msg=self.role, uses_llm=self.uses_llm,
                        allowed_tools=sorted(self.allowed_tools))
        t0 = time.time()
        last_exc: Exception | None = None
        attempts = 0
        output = None
        for attempt in range(1, self.max_attempts + 1):
            attempts = attempt
            if time.time() - t0 > self.timeout_s:
                self.error(f"timeout after {self.timeout_s}s")
                break
            try:
                output = self.run(payload)
                last_exc = None
                break
            except ToolPermissionError as e:
                last_exc = e
                self.error(f"permission: {e}")
                break  # never retry permission violations
            except SafetyBlocked as e:
                last_exc = e
                self.error(f"safety: {e}")
                break  # never retry or fall back around a safety block
            except Exception as e:  # noqa: BLE001
                last_exc = e
                self.error(f"attempt {attempt}: {type(e).__name__}: {e}")
                self.logger.log(self.name, "traceback", tb=traceback.format_exc()[-2000:])
        if isinstance(last_exc, SafetyBlocked):
            status = "blocked"
            self._metrics["safety"] = {"stage": last_exc.stage, "categories": last_exc.categories,
                                       "method": last_exc.method}
        elif last_exc is not None:
            status = "failed"
        elif self._fallbacks:
            status = "degraded"
        else:
            status = "success"
        res = AgentResult(agent=self.name, status=status, output=output,
                          errors=list(self._errors), fallbacks=list(self._fallbacks),
                          attempts=attempts, duration_s=round(time.time() - t0, 3),
                          tool_calls=list(self._calls), metrics=dict(self._metrics))
        self.logger.log(self.name, "end", status=status, duration_s=res.duration_s,
                        fallbacks=res.fallbacks, errors=res.errors[-3:])
        return res
