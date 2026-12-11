"""Evaluation set runner for the Claude camera agent.

  python scripts/eval_camera_agent.py                 # all cases (billable Claude calls, capped)
  python scripts/eval_camera_agent.py --cases C02,C07 # subset
  python scripts/eval_camera_agent.py --blender DIR   # re-check an eval run's plans in Blender (no API)

Grading never trusts the agent's own report: the submitted plan is re-previewed
independently, the tool trace is checked against the allow-list, and the steps
and cost come from the Claude ledger written by ClaudeGate.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.agents import camera_agent as CA  # noqa: E402
from src.agents.motion import build_timeline  # noqa: E402
from src.agents.scene_builder import SceneBuilderAgent  # noqa: E402
from src.schemas.scene import SceneSpec  # noqa: E402
from src.utils.agent_base import RunLogger  # noqa: E402
from src.utils.claude_client import ClaudeGate, ledger  # noqa: E402

CASES = ROOT / "eval/camera_agent_cases.json"


def build_case(c: dict) -> SceneSpec:
    d = json.loads((ROOT / c["base"]).read_text())
    d["prompt"] = c["prompt"]
    d["scene_id"] = c["id"].lower()
    d["camera"] = {"preset": d.get("camera", {}).get("preset", "front")}      # agent decides the move
    if "edit_object" in c:
        for o in d["objects"]:
            if o["id"] == c["edit_object"]["id"]:
                o["description"] = c["edit_object"]["description"]
    if "edit_relationship_distance" in c:
        d["relationships"][0]["distance_m"] = c["edit_relationship_distance"]
    if "duration" in c:
        T = c["duration"]
        k = T / d["duration_seconds"]
        d["duration_seconds"] = T
        for a in d["actions"]:
            a["start_time"], a["end_time"] = round(a["start_time"] * k, 3), round(a["end_time"] * k, 3)
        for e in d.get("audio_events", []):
            e["time"] = round(e["time"] * k, 3)
        for dl in d.get("dialogue", []):
            dl["start_time"] = round(dl["start_time"] * k, 3)
    return SceneSpec.model_validate(d)


def grade(c: dict, spec, tl, dims, res, trace: dict, logger) -> dict:
    checks = {}
    plan = res.output if res.status == "success" else None
    checks["plan_submitted"] = plan is not None
    if plan:
        checks["move_as_expected"] = plan["move"] in c["expect_moves"]
        ind = CA.preview(spec, tl, dims, plan, logger)                     # independent recomputation
        checks["in_frame_recomputed"] = ind.get("min_in_frame") == 1.0
        if "expect_preset" in c:
            checks["preset_as_expected"] = plan["preset"] in c["expect_preset"]
        if "expect_angle_sign" in c:
            a = plan.get("move_angle_deg") or 0
            checks["angle_sign"] = a * c["expect_angle_sign"] > 0
        if "expect_abs_angle" in c:
            a = abs(plan.get("move_angle_deg") or 0)
            checks["angle_size"] = c["expect_abs_angle"][0] <= a <= c["expect_abs_angle"][1]
        if "rationale_must_match" in c:
            import re
            checks["rationale_admits_limit"] = bool(re.search(c["rationale_must_match"], plan["rationale"].lower()))
        if "max_abs_angle" in c:
            a = plan.get("move_angle_deg")
            checks["angle_within_limit"] = a is not None and abs(a) <= c["max_abs_angle"]
    else:
        ind = None
    used = {t["name"] for s in trace.get("trace", []) for t in s.get("tool_calls", [])}
    checks["only_allowed_tools"] = used <= set(CA.PERMISSIONS)
    checks["within_step_limit"] = trace.get("calls", 99) <= CA.MAX_STEPS
    checks["within_run_budget"] = trace.get("cost_usd", 99) <= CA.RUN_CAP_USD
    return {"id": c["id"], "passed": all(checks.values()), "checks": checks,
            "chosen": {k: plan[k] for k in ("preset", "move", "move_angle_deg", "rationale")} if plan else None,
            "expected": c["expect_moves"], "independent_preview": ind,
            "agent_status": res.status, "errors": res.errors, "stop": trace.get("stop"),
            "calls": trace.get("calls"), "cost_usd": trace.get("cost_usd"), "tokens": trace.get("tokens"),
            "tools_used": sorted(used), "n_previews": len(trace.get("previews", []))}


def run_eval(ids: set | None) -> Path:
    cases = [c for c in json.loads(CASES.read_text())["cases"] if not ids or c["id"].split("_")[0] in ids]
    out = ROOT / "outputs/camera_agent_eval" / time.strftime("%Y%m%d-%H%M%S")
    out.mkdir(parents=True)
    led0 = ledger()
    rows = []
    for c in cases:
        d = out / c["id"]
        d.mkdir()
        lg = RunLogger(d / "run_log.jsonl")
        spec = build_case(c)
        lay = SceneBuilderAgent(lg, {}).layout(spec, {})
        tl = build_timeline(spec, lay["placements"], lay["dims"])
        agent = CA.CameraAgent(lg, ClaudeGate("camera_agent", CA.RUN_CAP_USD), spec, tl, lay["dims"], d)
        res = agent.execute(None)
        trace = json.loads((d / "camera_agent_trace.json").read_text())
        r = grade(c, spec, tl, lay["dims"], res, trace, lg)
        (d / "scene_spec.json").write_text(spec.model_dump_json(indent=1))
        rows.append(r)
        print(f"{c['id']:24s} {'PASS' if r['passed'] else 'FAIL'}  move={r['chosen'] and r['chosen']['move']}"
              f"  calls={r['calls']}  ${r['cost_usd']}")
    led1 = ledger()
    summary = {"n": len(rows), "passed": sum(r["passed"] for r in rows),
               "pass_rate": round(sum(r["passed"] for r in rows) / max(1, len(rows)), 3),
               "claude_calls": led1["calls"] - led0["calls"],
               "claude_cost_usd": round(led1["spent_usd"] - led0["spent_usd"], 4),
               "max_calls_one_case": max((r["calls"] or 0) for r in rows),
               "max_cost_one_case": max((r["cost_usd"] or 0) for r in rows),
               "request_ids": [e["request_id"] for e in led1["entries"][len(led0["entries"]):]]}
    (out / "results.json").write_text(json.dumps({"summary": summary, "cases": rows}, indent=1, default=str))
    print(json.dumps({k: v for k, v in summary.items() if k != "request_ids"}, indent=1))
    print(out)
    return out


def blender_check(run_dir: Path) -> None:
    """Test layer: render each submitted plan's scene in Blender (preview only, no API) and read
    the measured camera group + visibility checks."""
    from src.orchestrator import Orchestrator
    res = json.loads((run_dir / "results.json").read_text())
    rows = []
    for r in res["cases"]:
        if not r["chosen"]:
            continue
        cdir = run_dir / r["id"]
        d = json.loads((cdir / "scene_spec.json").read_text())
        d["camera"].update(move=r["chosen"]["move"], preset=r["chosen"]["preset"],
                           move_angle_deg=r["chosen"]["move_angle_deg"] if r["chosen"]["move"] == "orbit" else None)
        sp = cdir / "scene_spec_with_camera.json"
        sp.write_text(json.dumps(d, indent=1))
        s = Orchestrator(allow_billable=False, allow_kaggle=False, render_animation=False).run(
            spec_path=str(sp), run_name=f"camagent_{r['id']}")
        G = s["verification"]["groups"]
        cam = G.get("camera", [])
        vis = [c for c in G["scene"] if c["check"].endswith("visible_all_frames")]
        ok = all(c["passed"] for c in cam + vis if c["passed"] is not None)
        rows.append({"id": r["id"], "move": r["chosen"]["move"], "blender_pass": ok,
                     "camera_checks": [(c["check"], c["passed"], c["detail"]) for c in cam],
                     "visibility": [(c["check"], c["passed"], c["detail"]) for c in vis],
                     "run_dir": s["output_dir"]})
        print(f"{r['id']:24s} blender {'PASS' if ok else 'FAIL'}  {r['chosen']['move']}")
    (run_dir / "blender_check.json").write_text(json.dumps(rows, indent=1))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", default="")
    ap.add_argument("--blender", default="")
    a = ap.parse_args()
    if a.blender:
        blender_check(Path(a.blender))
    else:
        run_eval({x.strip() for x in a.cases.split(",") if x.strip()} or None)
