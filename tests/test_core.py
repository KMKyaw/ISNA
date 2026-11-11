"""Unit tests for deterministic components (no network, no Blender)."""
import json
import math
from pathlib import Path

import numpy as np
import pytest
from pydantic import ValidationError

from src.agents.audio import AudioAgent, SR, synth
from src.agents.layout import check_relation, solve_layout
from src.agents.motion import build_timeline
from src.agents.verification import detect_onsets, relation_on_bboxes
from src.schemas.scene import RelationType, SceneSpec
from src.utils.agent_base import Agent, RunLogger, ToolPermissionError

ROOT = Path(__file__).resolve().parents[1]


def base(**kw):
    d = {"scene_id": "t", "description": "d", "duration_seconds": 6, "fps": 24,
         "objects": [{"id": "robot", "description": "robot", "category": "robot", "size_m": 1.2},
                     {"id": "ball", "description": "ball", "category": "ball", "size_m": 0.3,
                      "asset_type": "primitive", "primitive_fallback": "sphere"}]}
    d.update(kw)
    return d


# ---------------------------------------------------------------- schema
def test_rejects_unsupported_action():
    with pytest.raises(ValidationError):
        SceneSpec.model_validate(base(actions=[{"actor": "robot", "type": "teleport", "start_time": 0, "end_time": 1}]))


def test_rejects_unknown_reference_and_bad_time():
    with pytest.raises(ValidationError):
        SceneSpec.model_validate(base(relationships=[{"subject": "robot", "predicate": "left_of", "object": "cat"}]))
    with pytest.raises(ValidationError):
        SceneSpec.model_validate(base(actions=[{"actor": "robot", "type": "move", "start_time": 2, "end_time": 1}]))
    with pytest.raises(ValidationError):
        SceneSpec.model_validate(base(actions=[{"actor": "robot", "type": "kick", "start_time": 0, "end_time": 1}]))


def test_rejects_code_like_ids():
    with pytest.raises(ValidationError):
        SceneSpec.model_validate(base(objects=[{"id": "__import__('os')", "description": "x"}]))


def test_planner_specs_validate():
    for f in sorted((ROOT / "outputs" / "m2_planner").glob("test*_spec.json")):
        SceneSpec.model_validate_json(f.read_text())


# ---------------------------------------------------------------- layout
@pytest.mark.parametrize("pred", [p for p in RelationType])
def test_layout_satisfies_each_relation(pred):
    spec = SceneSpec.model_validate(base(relationships=[{"subject": "ball", "predicate": pred.value, "object": "robot"}]))
    dims = {"robot": (0.6, 0.5, 1.2), "ball": (0.3, 0.3, 0.3)}
    P = solve_layout(spec, dims)
    ok, det = check_relation(P["ball"], pred, P["robot"])
    assert ok, det


def test_approach_gets_space():
    spec = SceneSpec.model_validate(base(
        relationships=[{"subject": "robot", "predicate": "near", "object": "ball"}],
        actions=[{"actor": "robot", "type": "approach", "target": "ball", "start_time": 0, "end_time": 2}]))
    P = solve_layout(spec, {"robot": (0.6, 0.5, 1.2), "ball": (0.3, 0.3, 0.3)})
    assert math.dist(P["robot"].position[:2], P["ball"].position[:2]) >= 2.2


# ---------------------------------------------------------------- motion
def kick_spec():
    return SceneSpec.model_validate(base(
        relationships=[{"subject": "robot", "predicate": "left_of", "object": "ball"}],
        actions=[{"id": "a0", "actor": "robot", "type": "approach", "target": "ball", "start_time": 0, "end_time": 2},
                 {"id": "a1", "actor": "robot", "type": "kick", "target": "ball", "start_time": 2, "end_time": 2.2},
                 {"id": "a2", "actor": "ball", "type": "roll", "start_time": 2.5, "end_time": 5}],
        audio_events=[{"type": "impact", "time": 2.5, "linked_action": "a1"}]))


def test_kick_contact_anchors_roll_and_sound():
    spec = kick_spec()
    dims = {"robot": (0.6, 0.5, 1.2), "ball": (0.3, 0.3, 0.3)}
    P = solve_layout(spec, dims)
    tl = build_timeline(spec, P, dims)
    contact = [e for e in tl.events if e.type == "contact"][0]
    assert abs(contact.time - 2.3) < 1e-6           # kick lengthened to 0.6 s, contact at midpoint
    fr = tl.frames["ball"]
    c = contact.frame
    # ball static before contact, moving after
    assert fr[c - 3]["location"][:2] == fr[0]["location"][:2]
    assert math.dist(fr[-1]["location"][:2], fr[c]["location"][:2]) > 1.0
    # robot ends approach touching the ball
    rob_end = tl.frames["robot"][spec.t2f(2.0) - 1]["location"]
    gap = abs(fr[0]["location"][0] - rob_end[0]) - 0.3 - 0.15
    assert gap < 0.1
    # sound anchored to the animation contact, not the planner time
    ev = AudioAgent.anchor(AudioAgent.__new__(AudioAgent), spec, tl)
    imp = [e for e in ev if e["type"] == "impact"][0]
    assert imp["anchored_to"] == contact.id and abs(imp["time"] - 2.3) < 1e-6


def test_roll_no_slip_and_stays_on_ground():
    spec = SceneSpec.model_validate(base(actions=[{"actor": "ball", "type": "roll", "start_time": 0, "end_time": 3,
                                                   "distance_m": 2.0, "direction": [1, 0]}]))
    dims = {"robot": (0.6, 0.5, 1.2), "ball": (0.3, 0.3, 0.3)}
    tl = build_timeline(spec, solve_layout(spec, dims), dims)
    for f in tl.frames["ball"]:
        assert abs(f["location"][2] - 0.0) < 0.31   # origin compensation keeps centre at r


# ---------------------------------------------------------------- audio / verification
def test_onset_detection_precision():
    n = int(3 * SR)
    x = np.zeros(n, np.float32)
    rng = np.random.default_rng(0)
    for t in (0.5, 1.75):
        s = synth("impact", rng)
        i = int(t * SR)
        x[i:i + len(s)] += s[: n - i]
    on = detect_onsets(x)
    assert len(on) == 2 and all(abs(a - b) < 0.01 for a, b in zip(on, (0.5, 1.75)))


def test_relation_on_measured_bboxes():
    s = {"bbox_min": [-2, -0.2, 0], "bbox_max": [-1.6, 0.2, 0.4]}
    o = {"bbox_min": [-0.5, -0.5, 0], "bbox_max": [0.5, 0.5, 1]}
    assert relation_on_bboxes(RelationType.left_of, s, o)[0]
    assert not relation_on_bboxes(RelationType.right_of, s, o)[0]


# ---------------------------------------------------------------- harness
def test_tool_permissions_enforced(tmp_path):
    class A(Agent):
        name = "a"
        allowed_tools = frozenset({"ok"})

        def run(self, p):
            return self.tool("forbidden")
    r = A(RunLogger(tmp_path / "l.jsonl"), {"ok": lambda: 1, "forbidden": lambda: 2}).execute({})
    assert r.status == "failed" and any("permission" in e for e in r.errors) and r.attempts == 1


def test_onset_not_masked_by_continuous_sound():
    n = int(4 * SR)
    x = np.zeros(n, np.float32)
    rng = np.random.default_rng(1)
    r = synth("roll", rng) * 0.8
    i0 = int(1.9 * SR); x[i0:i0 + len(r)] += r          # rumble starts slightly before impact
    s = synth("impact", rng); i1 = int(2.0 * SR); x[i1:i1 + len(s)] += s
    on = detect_onsets(x)
    assert any(abs(t - 2.0) < 0.01 for t in on), on


def test_directional_relation_wins_over_beside():
    spec = SceneSpec.model_validate(base(relationships=[
        {"subject": "ball", "predicate": "beside", "object": "robot"},
        {"subject": "ball", "predicate": "left_of", "object": "robot"}]))
    P = solve_layout(spec, {"robot": (0.6, 0.5, 1.2), "ball": (0.3, 0.3, 0.3)})
    for r in spec.relationships:
        ok, det = check_relation(P["ball"], r.predicate, P["robot"])
        assert ok, (r.predicate, det)


def test_orbit_full_lap_faces_tangent_then_fly():
    spec = SceneSpec.model_validate({
        "scene_id": "car", "description": "d", "duration_seconds": 10, "fps": 24,
        "objects": [{"id": "barn", "description": "barn", "category": "barn", "size_m": 4.0},
                    {"id": "car", "description": "car", "category": "car", "size_m": 1.5}],
        "relationships": [{"subject": "car", "predicate": "in_front_of", "object": "barn"}],
        "actions": [{"id": "a0", "actor": "car", "type": "orbit", "target": "barn", "start_time": 0, "end_time": 6,
                     "angle_deg": 360},
                    {"id": "a1", "actor": "car", "type": "fly", "start_time": 6.5, "end_time": 9.5, "height_m": 3}]})
    dims = {"barn": (4.0, 3.5, 3.0), "car": (0.7, 1.5, 0.6)}
    P = solve_layout(spec, dims)
    bx, by = P["barn"].position[:2]
    r0 = math.dist(P["car"].position[:2], (bx, by))
    assert r0 >= math.hypot(4.0, 3.5) / 2 + 0.75 + 0.6 - 1e-6      # orbit radius clears the barn
    tl = build_timeline(spec, P, dims)
    fr = tl.frames["car"]
    end_orbit = fr[spec.t2f(6.0) - 1]["location"]
    assert math.dist(end_orbit[:2], fr[0]["location"][:2]) < 0.05     # full lap returns to start
    # heading along tangent mid-orbit
    k = spec.t2f(3.0) - 1
    a, b = fr[k]["location"], fr[k + 1]["location"]
    w, x, y, z = fr[k]["quat"]
    yaw = math.degrees(math.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z)))
    travel = math.degrees(math.atan2(b[0] - a[0], -(b[1] - a[1])))
    assert abs((yaw - travel + 180) % 360 - 180) < 10
    assert abs(fr[-1]["location"][2] - 3.0) < 1e-6                   # climbed to 3 m


# ---------------------------------------------------------------- guardrail
from types import SimpleNamespace

from src.utils import safety


def test_local_screen_flags_obvious_and_passes_benign():
    assert safety.local_screen(["A gory scene where a robot dismembers a person"]).flagged
    for p in ("A robot approaches a ball and kicks it.", "A wooden chair stands beside a round table.",
              "A car driving around the barnhouse and then fly up into the air as a flying car"):
        assert not safety.local_screen([p]).flagged, p


def test_refusal_and_image_block_detection():
    resp = SimpleNamespace(output=[SimpleNamespace(content=[SimpleNamespace(type="refusal", refusal="I can't help")])])
    assert safety.is_refusal(resp) == "I can't help"
    assert safety.is_refusal(SimpleNamespace(output=[])) is None
    assert safety.is_image_safety_block(Exception("Error code: 400 - moderation_blocked: rejected by the safety system"))
    assert not safety.is_image_safety_block(Exception("rate limit"))


def test_safety_block_is_not_retried_and_marks_blocked(tmp_path):
    class A(Agent):
        name = "a"
        max_attempts = 3
        calls = 0

        def run(self, p):
            A.calls += 1
            raise safety.SafetyBlocked("planning", [], "model_refusal")
    r = A(RunLogger(tmp_path / "l.jsonl")).execute({})
    assert r.status == "blocked" and A.calls == 1 and r.metrics["safety"]["method"] == "model_refusal"


def test_flagged_prompt_stops_before_planner(monkeypatch, tmp_path):
    import src.orchestrator as orch
    monkeypatch.setattr(orch, "check_texts", lambda texts: safety.SafetyVerdict(True, ["violence/graphic"], "test"))
    monkeypatch.setattr(orch.settings, "OUTPUTS", tmp_path)

    def boom(*a, **k):
        raise AssertionError("planner must not run")
    monkeypatch.setattr(orch.ScenePlannerAgent, "execute", boom)
    s = orch.Orchestrator(allow_billable=True).run(prompt="x", run_name="t")
    assert s["aborted"].startswith("blocked by content guardrail at input_prompt")
    assert s["safety_checks"][0]["flagged"] and s["final_mp4"] is None


# ---------------------------------------------------------------- background music
from src.agents.audio import duck_curve, synth_music


@pytest.mark.parametrize("mood", ["calm", "playful", "upbeat", "dramatic"])
def test_music_bed_has_no_sharp_onsets_and_keeps_impact_detectable(mood):
    mus, info = synth_music(mood, 6.0)
    assert info["mood"] == mood and len(mus) == 6 * SR
    bed = mus * 0.22
    assert detect_onsets(bed) == [], f"{mood}: music alone produced onsets"
    x = bed.copy()
    s = synth("impact", np.random.default_rng(3))
    i = int(2.5 * SR); x[i:i + len(s)] += s[: len(x) - i]
    on = detect_onsets(x)
    assert any(abs(t - 2.5) < 0.01 for t in on), on


def test_duck_curve_lowers_music_during_speech():
    g = duck_curve(4 * SR, [(1.0, 2.0)])
    assert abs(g[int(1.5 * SR)] - 0.35) < 1e-6 and g[int(3.5 * SR)] == 1.0 and g[int(0.2 * SR)] == 1.0


# ---------------------------------------------------------------- learned rigging (UniRig)
from src.agents import rigging


def test_unirig_frame_mapping_recovers_scale_and_offset():
    rng = np.random.default_rng(5)
    mesh = rng.uniform([-0.3, -0.2, 0.0], [0.3, 0.2, 1.2], (500, 3))
    c0 = (mesh.min(0) + mesh.max(0)) / 2
    s0 = (mesh.max(0) - mesh.min(0)).max() / 2
    unirig = (mesh - c0) / s0                       # UniRig-style normalisation into [-1, 1]
    s, c = rigging.to_mesh_frame(mesh, unirig)
    assert np.allclose(unirig * s + c, mesh, atol=1e-9)


def test_real_unirig_outputs_validate():
    jobs = sorted((ROOT / "assets" / "rigs" / "jobs").glob("*_result.json"))
    if not jobs:
        pytest.skip("no UniRig job outputs on this machine")
    r = json.loads(jobs[0].read_text())
    out, errs = rigging.verify_rig_outputs(Path(r["output_dir"]), r["job_id"], list(r["verified_assets"]))
    assert not errs and all(a["valid"] and a["joints"] >= 4 for a in out["assets"].values())
    assert all(abs(a["weights_sum_mean"] - 1.0) < 1e-3 for a in out["assets"].values())
