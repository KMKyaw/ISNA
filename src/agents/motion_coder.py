"""Agent 5a - Motion Coder (genuine LLM code generation, sandboxed).

For an action of type ``custom`` ("the robot does a backflip", "the ball wobbles
and hops twice") the LLM writes a small *pure* Python function

    def motion(p, ctx):  ->  (forward_m, right_m, up_m, turn_deg, pitch_deg, roll_deg)

giving the actor's offset from its pose at the start of the action, in the
actor's own frame, at progress ``p`` in [0, 1].

The generated code is never run inside Blender and never gets ``bpy``. Layers:

1. Static check (AST allow-list): exactly one ``def motion(p, ctx)``; only
   arithmetic, ``if``/``for range``, ``math.<allow-listed>``, a few builtins and
   ``ctx["key"]`` reads. No imports, attributes other than ``math.x``, dunders,
   lambdas, while loops, comprehensions, strings (except a docstring / ctx keys).
2. Isolated execution: a separate ``python -I`` process with an empty
   environment, a temp working directory, CPU-time and memory limits, a wall
   timeout, and stripped builtins.
3. Output validation: 241 finite samples, starts at the rest pose, bounded
   extent, no teleporting between samples, stays above the ground.
4. Repair loop: validation errors go back to the model (bounded attempts); if
   every attempt fails the actor simply holds still and the fallback is logged.

Only the validated samples (numbers) flow on to the Animation agent and then
into Blender as keyframes; Verification later checks that Blender's evaluated
object really follows them.
"""
from __future__ import annotations

import ast
import hashlib
import json
import math
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from pydantic import BaseModel, Field

from config import settings
from src.utils.agent_base import Agent

N_SAMPLES = 240                    # samples over p in [0, 1] -> 241 values
MAX_ATTEMPTS = 3
CACHE = settings.OUTPUTS / "custom_motion_cache"

MATH_OK = {"sin", "cos", "tan", "asin", "acos", "atan", "atan2", "sqrt", "exp", "log", "pi", "e", "tau",
           "radians", "degrees", "floor", "ceil", "fabs", "hypot", "copysign", "pow", "isfinite"}
CALL_OK = {"abs", "min", "max", "round", "float", "int", "range"}
CTX_KEYS = {"size_m", "height_m", "width_m", "duration_s", "target_distance_m", "target_bearing_deg"}
NODE_OK = (ast.Module, ast.FunctionDef, ast.arguments, ast.arg, ast.Return, ast.Assign, ast.AugAssign,
           ast.If, ast.For, ast.Pass, ast.Break, ast.Continue, ast.BinOp, ast.UnaryOp, ast.BoolOp,
           ast.Compare, ast.IfExp, ast.Call, ast.Name, ast.Load, ast.Store, ast.Constant, ast.Tuple,
           ast.Subscript, ast.Attribute, ast.Expr,
           ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod, ast.Pow, ast.USub, ast.UAdd,
           ast.Not, ast.And, ast.Or, ast.Eq, ast.NotEq, ast.Lt, ast.LtE, ast.Gt, ast.GtE)

LIMITS = {"max_horizontal_m": 8.0, "max_up_m": 6.0, "max_angle_deg": 1080.0,
          "max_step_m": 0.25, "max_step_deg": 30.0, "start_tol": 0.02}


# ---------------------------------------------------------------- 1. static check

def check_code(src: str) -> list[str]:
    errs: list[str] = []
    if len(src) > 4000:
        return [f"code too long ({len(src)} chars > 4000)"]
    try:
        tree = ast.parse(src)
    except SyntaxError as e:
        return [f"syntax error: {e}"]
    if len(tree.body) != 1 or not isinstance(tree.body[0], ast.FunctionDef) or tree.body[0].name != "motion":
        return ["the code must be exactly one top-level function `def motion(p, ctx):` (no imports, no globals)"]
    fn = tree.body[0]
    a = fn.args
    if [x.arg for x in a.args] != ["p", "ctx"] or a.vararg or a.kwarg or a.kwonlyargs or a.defaults \
            or a.posonlyargs or fn.decorator_list:
        errs.append("signature must be exactly `def motion(p, ctx):` with no defaults or decorators")
    n_nodes = 0
    for node in ast.walk(tree):
        n_nodes += 1
        if not isinstance(node, NODE_OK):
            errs.append(f"line {getattr(node, 'lineno', '?')}: {type(node).__name__} is not allowed")
            continue
        if isinstance(node, ast.FunctionDef) and node is not fn:
            errs.append(f"line {node.lineno}: nested functions are not allowed")
        if isinstance(node, ast.Name) and (node.id.startswith("_") or node.id in ("ctx_", "eval", "exec", "open")):
            errs.append(f"line {node.lineno}: name {node.id!r} is not allowed")
        if isinstance(node, ast.Attribute):
            if not (isinstance(node.value, ast.Name) and node.value.id == "math" and node.attr in MATH_OK):
                errs.append(f"line {node.lineno}: only math.<{', '.join(sorted(MATH_OK))}> attributes are allowed")
        if isinstance(node, ast.Call):
            f = node.func
            ok = (isinstance(f, ast.Name) and f.id in CALL_OK) or (
                isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) and f.value.id == "math")
            if not ok or node.keywords:
                errs.append(f"line {node.lineno}: call not allowed (allowed: {', '.join(sorted(CALL_OK))}, math.*)")
        if isinstance(node, ast.Subscript):
            if not (isinstance(node.value, ast.Name) and node.value.id == "ctx" and isinstance(node.slice, ast.Constant)
                    and node.slice.value in CTX_KEYS):
                errs.append(f"line {node.lineno}: only ctx[\"key\"] subscripts with keys {sorted(CTX_KEYS)} are allowed")
        if isinstance(node, ast.For):
            it = node.iter
            if not (isinstance(it, ast.Call) and isinstance(it.func, ast.Name) and it.func.id == "range"):
                errs.append(f"line {node.lineno}: for-loops may only iterate over range(...)")
            if node.orelse:
                errs.append(f"line {node.lineno}: for-else is not allowed")
        if isinstance(node, ast.Constant) and isinstance(node.value, (str, bytes)):
            parent_ok = False
            for par in ast.walk(tree):
                if isinstance(par, ast.Subscript) and par.slice is node:
                    parent_ok = True
                if isinstance(par, ast.Expr) and par.value is node and fn.body and fn.body[0] is par:
                    parent_ok = True
            if not parent_ok or "__" in str(node.value):
                errs.append(f"line {node.lineno}: string constants are only allowed as a docstring or ctx key")
        if isinstance(node, ast.Expr) and not (fn.body and fn.body[0] is node and isinstance(node.value, ast.Constant)):
            errs.append(f"line {node.lineno}: bare expressions are not allowed")
    if n_nodes > 600:
        errs.append(f"code too complex ({n_nodes} AST nodes > 600)")
    return sorted(set(errs))


# ---------------------------------------------------------------- 2. isolated execution

_RUNNER = r'''
import json, math, sys, types
try:
    import resource
    resource.setrlimit(resource.RLIMIT_CPU, (2, 2))
    try:
        resource.setrlimit(resource.RLIMIT_AS, (512 * 1024 * 1024, 512 * 1024 * 1024))
    except Exception:
        pass
    resource.setrlimit(resource.RLIMIT_NOFILE, (16, 16))
except Exception:
    pass
d = json.loads(sys.stdin.read())
safe_math = types.SimpleNamespace(**{k: getattr(math, k) for k in d["math_ok"]})
B = {"abs": abs, "min": min, "max": max, "round": round, "float": float, "int": int, "range": range}
g = {"__builtins__": B, "math": safe_math}
exec(compile(d["code"], "<motion>", "exec"), g)
f = g["motion"]
out = []
n = d["n"]
for k in range(n + 1):
    r = f(k / n, dict(d["ctx"]))
    if not isinstance(r, (tuple, list)) or len(r) != 6:
        raise ValueError(f"motion() must return a tuple of 6 numbers, got {r!r}"[:200])
    out.append([float(x) for x in r])
sys.stdout.write(json.dumps(out))
'''


def sandbox_run(code: str, ctx: dict, n: int = N_SAMPLES, timeout_s: float = 5.0) -> list[list[float]]:
    errs = check_code(code)
    if errs:
        raise ValueError("static check failed: " + "; ".join(errs))
    payload = json.dumps({"code": code, "ctx": ctx, "n": n, "math_ok": sorted(MATH_OK)})
    with tempfile.TemporaryDirectory() as td:
        try:
            r = subprocess.run([sys.executable, "-I", "-S", "-c", _RUNNER], input=payload, capture_output=True,
                               text=True, timeout=timeout_s, cwd=td, env={"PATH": "/usr/bin:/bin"})
        except subprocess.TimeoutExpired:
            raise ValueError(f"sandbox timeout: motion() took longer than {timeout_s}s for {n + 1} samples")
    if r.returncode < 0:
        sig = -r.returncode
        why = {24: "CPU time limit (2 s)", 9: "killed", 11: "crashed"}.get(sig, f"signal {sig}")
        raise ValueError(f"sandbox stopped motion(): {why}")
    if r.returncode != 0:
        tail = (r.stderr or "").strip().splitlines()[-1:] or [f"exit code {r.returncode}"]
        raise ValueError(f"motion() raised in the sandbox: {tail[0][:300]}")
    return json.loads(r.stdout)


# ---------------------------------------------------------------- 3. output validation

def validate_samples(S: list[list[float]]) -> tuple[list[str], dict]:
    L = LIMITS
    errs: list[str] = []
    if len(S) != N_SAMPLES + 1:
        return [f"expected {N_SAMPLES + 1} samples, got {len(S)}"], {}
    for k, s in enumerate(S):
        if not all(math.isfinite(x) for x in s):
            return [f"non-finite value at p={k / N_SAMPLES:.3f}: {s}"], {}
    if max(abs(x) for x in S[0]) > L["start_tol"]:
        errs.append(f"motion(0, ctx) must return all zeros (rest pose), got {[round(x, 3) for x in S[0]]}")
    hmax = max(math.hypot(s[0], s[1]) for s in S)
    if hmax > L["max_horizontal_m"]:
        errs.append(f"horizontal offset reaches {hmax:.2f} m (limit {L['max_horizontal_m']} m)")
    umax, umin = max(s[2] for s in S), min(s[2] for s in S)
    if umax > L["max_up_m"]:
        errs.append(f"up offset reaches {umax:.2f} m (limit {L['max_up_m']} m)")
    if umin < -0.01:
        errs.append(f"up offset goes below the ground ({umin:.3f} m); up_m must stay >= 0")
    amax = max(abs(x) for s in S for x in s[3:])
    if amax > L["max_angle_deg"]:
        errs.append(f"an angle reaches {amax:.0f} deg (limit {L['max_angle_deg']:.0f})")
    worst_m, worst_d, at_m, at_d = 0.0, 0.0, 0, 0
    for k in range(1, len(S)):
        dm = math.dist(S[k][:3], S[k - 1][:3])
        dd = max(abs(S[k][i] - S[k - 1][i]) for i in range(3, 6))
        if dm > worst_m:
            worst_m, at_m = dm, k
        if dd > worst_d:
            worst_d, at_d = dd, k
    if worst_m > L["max_step_m"]:
        errs.append(f"teleport: position jumps {worst_m:.2f} m between p={(at_m - 1) / N_SAMPLES:.3f} and "
                    f"{at_m / N_SAMPLES:.3f} (limit {L['max_step_m']} m per 1/{N_SAMPLES} of the action)")
    if worst_d > L["max_step_deg"]:
        errs.append(f"rotation jumps {worst_d:.0f} deg between consecutive samples near p={at_d / N_SAMPLES:.3f} "
                    f"(limit {L['max_step_deg']:.0f})")
    path = sum(math.dist(S[k][:2], S[k - 1][:2]) for k in range(1, len(S)))
    extent = {"path_m": round(path, 3), "max_up_m": round(umax, 3),
              "turn_deg": round(max(abs(s[3]) for s in S), 1),
              "max_pitch_deg": round(max(abs(s[4]) for s in S), 1),
              "max_roll_deg": round(max(abs(s[5]) for s in S), 1),
              "end": [round(x, 3) for x in S[-1]],
              "ends_on_ground": abs(S[-1][2]) <= 0.02}
    return errs, extent


def landings(S: list[list[float]]) -> list[float]:
    """Progress values where the actor comes back down onto the ground (for audio anchoring)."""
    out, air = [], False
    for k, s in enumerate(S):
        if s[2] > 0.05:
            air = True
        elif air and s[2] <= 0.01:
            out.append(k / N_SAMPLES)
            air = False
    return out


# ---------------------------------------------------------------- LLM side

class MotionProgram(BaseModel):
    summary: str = Field(description="one sentence: what the motion does over time")
    code: str = Field(description="the complete Python source of `def motion(p, ctx):`")


INSTRUCTIONS = f"""You write motion functions for a 3D animation engine.
Write ONE pure Python function:

    def motion(p, ctx):
        ...
        return (forward_m, right_m, up_m, turn_deg, pitch_deg, roll_deg)

p is the action's progress from 0.0 (start) to 1.0 (end). Return the actor's offset from its pose
at the start of the action, in the actor's own frame at that moment:
  forward_m  metres along the direction the actor faces   right_m  metres to the actor's right
  up_m       metres above its start height (never negative; 0 = on the ground)
  turn_deg   extra heading, positive = turn left (counter-clockwise seen from above)
  pitch_deg  tilt that lifts the nose/head is positive (a backflip is +360, a front flip -360)
  roll_deg   lean to the right positive (a cartwheel/barrel roll is 360)
Rotations pivot about the actor's centre.

Rules (the code is checked automatically and rejected otherwise):
- motion(0, ctx) must return exactly (0, 0, 0, 0, 0, 0). Motion must be smooth (no jumps).
- Only arithmetic, if/else, for-loops over range(), and math.{{{', '.join(sorted(MATH_OK))}}}
  (the name `math` is already available; do NOT import anything), plus abs/min/max/round/float/int/range.
- ctx is a dict; read it only as ctx["key"] with keys: {', '.join(sorted(CTX_KEYS))}.
  size_m/height_m/width_m describe the actor; duration_s is the action length;
  If the action has a target, the actor is first turned to face it, so forward_m moves towards it;
  target_distance_m is the free gap to the target's surface (do not travel further than that unless
  told to). Both are 0 when there is no target.
- No other names from outside, no attributes except math.<fn>, no strings except an optional docstring.
- Limits: horizontal offset <= {LIMITS['max_horizontal_m']} m, up <= {LIMITS['max_up_m']} m,
  angles <= {LIMITS['max_angle_deg']:.0f} deg.
- Make it physically plausible: ease in/out, jumps follow a parabola, land back on the ground (up=0)
  at the end unless told otherwise.
"""


PROGRAM_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["summary", "code"],
                  "properties": {"summary": {"type": "string"}, "code": {"type": "string"}}}


def claude_codegen(gate, messages: list) -> dict:
    """One Claude call -> {'program': MotionProgram|None, 'assistant_content': [...], 'model': str}."""
    resp = gate.create(purpose="motion_code", max_tokens=6000, effort="medium", system=INSTRUCTIONS,
                       messages=messages,
                       output_config={"format": {"type": "json_schema", "schema": PROGRAM_SCHEMA}})
    prog = None
    if resp.stop_reason not in ("refusal", "max_tokens"):
        from src.utils.claude_client import text_of
        try:
            prog = MotionProgram.model_validate_json(text_of(resp))
        except Exception:  # noqa: BLE001
            prog = None
    return {"program": prog, "assistant_content": resp.content, "model": resp.model,
            "stop_reason": resp.stop_reason}


class MotionCoderAgent(Agent):
    name = "motion_coder"
    role = "Write, sandbox and validate motion functions for custom actions"
    uses_llm = True
    allowed_tools = frozenset({"codegen", "sandbox_run"})   # codegen = budget-gated Claude call
    max_attempts = 1
    timeout_s = 300

    def run(self, payload: dict) -> dict:
        spec = payload["spec"]
        out_dir: Path = payload["out_dir"]
        allow_api: bool = payload.get("allow_api", False)
        results = {}
        for a in [x for x in spec.actions if x.type.value == "custom"]:
            ctx = payload["ctx"][a.id]
            results[a.id] = self._one(a, ctx, allow_api, out_dir)
        return results

    def _one(self, a, ctx: dict, allow_api: bool, out_dir: Path) -> dict:
        key = hashlib.sha256(json.dumps({"d": a.description, "ctx": ctx, "v": 3}, sort_keys=True).encode()).hexdigest()[:16]
        cache = CACHE / f"{key}.json"
        rec = {"action_id": a.id, "actor": a.actor, "description": a.description, "ctx": ctx, "cache_key": key}
        if cache.exists():
            c = json.loads(cache.read_text())
            S = self.tool("sandbox_run", c["code"], ctx)          # re-run: cache holds code, not trusted numbers
            errs, extent = validate_samples(S)
            if not errs:
                self.logger.log(self.name, "cache_hit", msg=f"{a.id}: reused cached motion code {key}")
                rec.update(status="ok", code=c["code"], summary=c["summary"], attempts=c["attempts"], samples=S,
                           extent=extent, validation="static check + sandbox + output limits", from_cache=True,
                           history=c.get("history", []))
                self._save(rec, out_dir)
                return rec
        if not allow_api:
            self.fallback(f"{a.id}: custom motion needs an LLM call but billable calls are not authorized; actor holds")
            rec.update(status="not_authorized", attempts=0)
            self._save(rec, out_dir)
            return rec
        model = "claude"
        messages = [{"role": "user", "content": f"Motion: {a.description}\nActor: {a.actor}\n"
                     f"Action duration: {a.end_time - a.start_time:.2f} s\nctx = {json.dumps(ctx)}"}]
        history = []
        for attempt in range(1, MAX_ATTEMPTS + 1):
            r = self.tool("codegen", messages)
            prog, model = r["program"], r["model"]
            if prog is None:
                errs = [f"model returned no parsable program (stop_reason={r['stop_reason']})"]
                code = ""
            else:
                code = prog.code.strip()
                try:
                    S = self.tool("sandbox_run", code, ctx)
                    errs, extent = validate_samples(S)
                except ValueError as e:
                    errs, S, extent = [str(e)], None, {}
            history.append({"attempt": attempt, "errors": errs, "code": code})
            self.logger.log(self.name, "attempt", msg=f"{a.id} attempt {attempt}: "
                            f"{'valid' if not errs else '; '.join(errs)[:300]}")
            if not errs:
                rec.update(status="ok", code=code, summary=prog.summary, attempts=attempt, samples=S, extent=extent,
                           validation="static check + sandbox + output limits", model=model, history=history,
                           from_cache=False)
                CACHE.mkdir(parents=True, exist_ok=True)
                cache.write_text(json.dumps({"code": code, "summary": prog.summary, "attempts": attempt,
                                             "history": history}, indent=1))
                self._save(rec, out_dir)
                return rec
            messages += [{"role": "assistant", "content": r["assistant_content"]},
                         {"role": "user", "content": "The function was rejected:\n- " + "\n- ".join(errs) +
                          "\nReturn a corrected complete function."}]
        self.fallback(f"{a.id}: no valid motion after {MAX_ATTEMPTS} attempts; actor holds still")
        rec.update(status="failed", attempts=MAX_ATTEMPTS, history=history, model=model)
        self._save(rec, out_dir)
        return rec

    @staticmethod
    def _save(rec: dict, out_dir: Path) -> None:
        out_dir.mkdir(parents=True, exist_ok=True)
        if rec.get("code"):
            (out_dir / f"custom_motion_{rec['action_id']}.py").write_text(
                f"# LLM-written motion for: {rec['description']}\n# validated in sandbox; NOT executed in Blender\n"
                + rec["code"] + "\n")
        slim = {k: v for k, v in rec.items() if k != "samples"}
        (out_dir / f"custom_motion_{rec['action_id']}.json").write_text(json.dumps(slim, indent=1))
