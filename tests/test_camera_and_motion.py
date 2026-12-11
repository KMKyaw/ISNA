"""Offline tests: sandboxed motion code, custom motions, camera moves, camera-agent harness.

No network: the camera agent runs against a scripted fake Claude client.
"""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from src.agents import camera_agent as CA
from src.agents.motion import build_timeline
from src.agents.motion_coder import N_SAMPLES, check_code, landings, sandbox_run, validate_samples
from src.agents.scene_builder import SceneBuilderAgent
from src.schemas.scene import SceneSpec
from src.utils import claude_client as CC
from src.utils.agent_base import RunLogger

ROOT = Path(__file__).resolve().parents[1]
CTX = {"size_m": 1.0, "height_m": 1.0, "width_m": 0.5, "duration_s": 2.0, "target_distance_m": 0.0,
       "target_bearing_deg": 0.0}
HOP = '''def motion(p, ctx):
    """two hops forward"""
    k = int(min(p * 2, 1.999))
    q = p * 2 - k
    return (0.6 * p, 0.0, 4 * 0.4 * q * (1 - q), 0.0, 0.0, 360.0 * p)
'''


# ---------------------------------------------------------------- sandbox
@pytest.mark.parametrize("src", [
    "import os\ndef motion(p, ctx):\n    return (0,0,0,0,0,0)",
    "def motion(p, ctx):\n    return ().__class__.__bases__",
    "def motion(p, ctx):\n    open('/etc/passwd')\n    return (0,0,0,0,0,0)",
    "def motion(p, ctx):\n    return (math.__dict__,0,0,0,0,0)",
    "def motion(p, ctx):\n    while True:\n        pass",
    "def motion(p, ctx):\n    return ([i for i in range(3)],0,0,0,0,0)",
    "def motion(p, ctx):\n    return (ctx.get('x'),0,0,0,0,0)",
    "def motion(p, ctx):\n    return (__import__('os'),0,0,0,0,0)",
    "def motion(p, ctx, extra=1):\n    return (0,0,0,0,0,0)",
    "def motion(p, ctx):\n    f = lambda x: x\n    return (0,0,0,0,0,0)",
])
def test_static_check_rejects_escapes(src):
    assert check_code(src)


def test_sandbox_runs_valid_code_and_detects_landings():
    S = sandbox_run(HOP, CTX)
    errs, ext = validate_samples(S)
    assert errs == [] and len(S) == N_SAMPLES + 1
    assert ext["max_up_m"] == pytest.approx(0.4, abs=0.01) and ext["ends_on_ground"]
    assert landings(S) == [0.5, 1.0]


def test_sandbox_cpu_limit_and_output_validation():
    with pytest.raises(ValueError, match="CPU|timeout"):
        sandbox_run("def motion(p, ctx):\n    s = 0\n    for i in range(10**12):\n        s += i\n"
                    "    return (0,0,0,0,0,0)", CTX, n=2)
    tele = sandbox_run("def motion(p, ctx):\n    return (5*p if p < 0.5 else 0, 0,0,0,0,0)", CTX)
    assert any("teleport" in e for e in validate_samples(tele)[0])
    under = sandbox_run("def motion(p, ctx):\n    return (0, 0, -0.5*p, 0,0,0)", CTX)
    assert any("below the ground" in e for e in validate_samples(under)[0])
    with pytest.raises(ValueError, match="6 numbers"):
        sandbox_run("def motion(p, ctx):\n    return (0, 0)", CTX, n=2)


# ---------------------------------------------------------------- scene helpers
def _scene(path="scenes/baseline_ball_cube.json", **cam):
    d = json.loads((ROOT / path).read_text())
    d["camera"] = {**d.get("camera", {}), **cam}
    spec = SceneSpec.model_validate(d)
    lay = SceneBuilderAgent(RunLogger(Path("/tmp/_isna_test_log.jsonl")), {}).layout(spec, {})
    return spec, lay


def test_custom_motion_drives_timeline_and_events():
    d = json.loads((ROOT / "scenes/ball_zigzag_crane.json").read_text())
    spec = SceneSpec.model_validate(d)
    lay = SceneBuilderAgent(RunLogger(Path("/tmp/_isna_test_log.jsonl")), {}).layout(spec, {})
    S = sandbox_run(HOP, CTX)
    tl = build_timeline(spec, lay["placements"], lay["dims"], {"a0": {"status": "ok", "samples": S}})
    z = [f["location"][2] for f in tl.frames["ball"]]
    assert max(z) > 0.3                                     # it hops
    assert any(e.type == "landing" and e.sound == "thud" for e in tl.events)
    assert tl.custom_motions[0]["status"] == "ok"
    tl2 = build_timeline(spec, lay["placements"], lay["dims"], {})   # missing -> actor holds
    assert len({tuple(f["location"]) for f in tl2.frames["ball"]}) == 1
    assert "holds still" in " ".join(tl2.adjustments)


def test_custom_motion_with_target_moves_towards_it():
    """With a target, the motion frame is turned to face it, so forward_m reduces the distance."""
    d = json.loads((ROOT / "scenes/ball_zigzag_crane.json").read_text())
    spec = SceneSpec.model_validate(d)
    assert spec.actions[0].target == "cube"
    lay = SceneBuilderAgent(RunLogger(Path("/tmp/_isna_test_log.jsonl")), {}).layout(spec, {})
    S = sandbox_run(HOP, CTX)
    tl = build_timeline(spec, lay["placements"], lay["dims"], {"a0": {"status": "ok", "samples": S}})
    cube = lay["placements"]["cube"].position

    def dist(f):
        return ((f["location"][0] - cube[0]) ** 2 + (f["location"][1] - cube[1]) ** 2) ** 0.5
    first, last = tl.frames["ball"][0], tl.frames["ball"][-1]
    fwd = S[-1][0]
    assert fwd > 0.3
    assert dist(first) - dist(last) == pytest.approx(fwd, abs=0.05)


# ---------------------------------------------------------------- camera moves
@pytest.mark.parametrize("move", ["static", "track", "pan", "orbit", "dolly_in", "dolly_out", "crane"])
def test_every_camera_move_keeps_objects_in_frame(move):
    spec, lay = _scene()
    tl = build_timeline(spec, lay["placements"], lay["dims"])
    r = CA.preview(spec, tl, lay["dims"], {"preset": "three_quarter", "move": move,
                                           "move_angle_deg": 120 if move == "orbit" else None},
                   RunLogger(Path("/tmp/_isna_test_log.jsonl")))
    assert r["min_in_frame"] == 1.0, r
    assert r["move_as_planned"] == move


# ---------------------------------------------------------------- camera agent harness (fake Claude)
def _block(kind, **kw):
    return NS(type=kind, **kw)


def _resp(blocks, stop="tool_use"):
    return NS(content=blocks, stop_reason=stop, model="claude-opus-5-5", _request_id="req_test",
              usage=NS(input_tokens=1000, output_tokens=200, cache_read_input_tokens=0,
                       cache_creation_input_tokens=0))


class FakeClient:
    def __init__(self, script):
        self.script = list(script)
        self.requests = []
        self.beta = NS(messages=NS(create=self._create))

    def _create(self, **kw):
        self.requests.append(kw)
        return self.script.pop(0) if self.script else _resp([_block("text", text="done")], "end_turn")


ORBIT = {"preset": "front", "move": "orbit", "move_angle_deg": 60}


@pytest.fixture()
def ledger(tmp_path, monkeypatch):
    monkeypatch.setattr(CC, "LEDGER", tmp_path / "ledger.json")
    monkeypatch.setattr(CC, "USAGE_LOG", tmp_path / "usage.jsonl")
    monkeypatch.setattr(CC, "KILL_FILE", tmp_path / "KILL")
    return tmp_path


def _agent(script, tmp, cap=0.2):
    spec, lay = _scene()
    tl = build_timeline(spec, lay["placements"], lay["dims"])
    gate = CC.ClaudeGate("camera_agent", cap, client=FakeClient(script))
    return CA.CameraAgent(RunLogger(tmp / "log.jsonl"), gate, spec, tl, lay["dims"], tmp), gate


def test_agent_happy_path_preview_then_submit(ledger):
    script = [_resp([_block("tool_use", id="t1", name="get_scene_brief", input={}),
                     _block("tool_use", id="t2", name="get_motion_envelope", input={})]),
              _resp([_block("tool_use", id="t3", name="preview_camera", input=ORBIT)]),
              _resp([_block("tool_use", id="t4", name="submit_camera_plan", input={**ORBIT, "rationale": "r"})])]
    ag, gate = _agent(script, ledger)
    res = ag.execute(None)
    assert res.status == "success" and res.output["move"] == "orbit"
    assert res.output["agent"]["steps"] == 3 and gate.calls == 3
    assert json.loads((ledger / "camera_plan.json").read_text())["move"] == "orbit"
    led = json.loads((ledger / "ledger.json").read_text())
    assert led["calls"] == 3 and led["spent_usd"] == pytest.approx(3 * (1000 * 4e-6 + 200 * 20e-6))
    req = gate.client().requests[0]
    assert req["fallbacks"] == "default" and req["model"] == "claude-opus-5-5"
    assert all(t["strict"] for t in req["tools"]) and "tool_choice" not in req


def test_agent_submit_requires_passing_preview_and_unknown_tool_denied(ledger):
    script = [_resp([_block("tool_use", id="t1", name="submit_camera_plan", input={**ORBIT, "rationale": "r"}),
                     _block("tool_use", id="t2", name="write_file", input={"path": "/etc/hosts"})])]
    ag, gate = _agent(script, ledger)
    res = ag.execute(None)
    assert res.status == "failed"                         # never submitted
    msgs = gate.client().requests[-1]["messages"]
    tool_results = [c for m in msgs if m["role"] == "user" and isinstance(m["content"], list) for c in m["content"]]
    assert "preview this exact plan" in tool_results[0]["content"]
    assert tool_results[1]["is_error"] and "not permitted" in tool_results[1]["content"]
    assert not (ledger / "camera_plan.json").exists()


def test_agent_step_limit(ledger):
    loop = [_resp([_block("tool_use", id=f"t{i}", name="get_scene_brief", input={})]) for i in range(10)]
    ag, gate = _agent(loop, ledger)
    res = ag.execute(None)
    assert res.status == "failed" and gate.calls == CA.MAX_STEPS


def test_budget_cap_and_kill_switch(ledger):
    ag, gate = _agent([], ledger, cap=0.001)               # worst case of one call > cap
    assert ag.execute(None).status == "failed" and gate.calls == 0
    (ledger / "KILL").write_text("1")
    ag2, gate2 = _agent([], ledger)
    assert ag2.execute(None).status == "failed" and gate2.calls == 0
    assert "kill switch" in json.loads((ledger / "camera_agent_trace.json").read_text())["stop"]
