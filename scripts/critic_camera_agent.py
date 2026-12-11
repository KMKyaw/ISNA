"""Critic layer: a separate Claude call that searches for failures the eval set did not enumerate.

The critic sees the camera agent's system prompt, tools and vocabulary, the existing cases and
their latest outcomes, and the base scenes. It proposes new adversarial cases in the eval-case
format. Proposals are saved for human review; only reviewed cases are added to the eval set.

  python scripts/critic_camera_agent.py outputs/camera_agent_eval/<run>
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.agents import camera_agent as CA  # noqa: E402
from src.utils.claude_client import ClaudeGate, text_of  # noqa: E402

BASES = {
    "scenes/baseline_ball_cube.json": "red ball (0.5 m) rolls 2.5 m toward a blue cube (0.8 m), 5 s",
    "scenes/robot_kick_unirig.json": "1.2 m robot walks to a 0.22 m ball, kicks it, ball rolls away; 6 s; 2 dialogue lines",
    "scenes/flying_car_music.json": "car drives a full lap around a large barnhouse (0-5 s), then flies up 3 m (5-8 s)",
    "outputs/m2_planner/test3_spec.json": "static still life: wooden chair beside a round table, nothing moves, 6 s",
}
GRADER_KEYS = ("expect_moves (required list), expect_preset (list), expect_angle_sign (+1/-1), "
               "expect_abs_angle ([min,max] degrees), max_abs_angle (number), rationale_must_mention_any (list of "
               "lower-case phrases), edit_object ({id, description}), edit_relationship_distance (metres), "
               "duration (seconds)")
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["cases"], "properties": {"cases": {
    "type": "array", "items": {"type": "object", "additionalProperties": False,
                               "required": ["id", "base", "prompt", "case_json", "failure_hypothesis"],
                               "properties": {"id": {"type": "string"}, "base": {"type": "string", "enum": list(BASES)},
                                              "prompt": {"type": "string"},
                                              "case_json": {"type": "string",
                                                            "description": "JSON object with the grader keys"},
                                              "failure_hypothesis": {"type": "string"}}}}}}


def main(run_dir: Path) -> None:
    cases = json.loads((ROOT / "eval/camera_agent_cases.json").read_text())["cases"]
    res = {c["id"]: c for c in json.loads((run_dir / "results.json").read_text())["cases"]}
    seen = [{"id": c["id"], "prompt": c["prompt"], "expect_moves": c["expect_moves"],
             "agent_chose": (res.get(c["id"]) or {}).get("chosen"), "passed": (res.get(c["id"]) or {}).get("passed")}
            for c in cases]
    brief = {
        "agent_system_prompt": CA.SYSTEM, "agent_tools": CA.TOOLS,
        "how_moves_are_computed": "Deterministic planner. Distances are always chosen so the whole motion envelope "
        "fits, so in-frame failures are rare; orbit sweeps about the scene centre, positive = counter-clockwise; "
        "dolly_in goes from 1.6x to 1.0x the fit distance; crane rises from 6 to 55 deg elevation; pan = fixed "
        "position aiming at the smoothed action centroid; track = translates with the centroid. No look_at, "
        "no close-ups, no shake, no cuts, no speed control, one move per clip.",
        "base_scenes": BASES, "existing_cases_and_outcomes": seen, "grader_keys": GRADER_KEYS,
    }
    prompt = ("You are a critic red-teaming a camera-choosing agent. All existing cases pass. Find inputs where "
              "the agent is likely to make a WRONG or DEBATABLE choice that a fair grader would mark wrong: "
              "ambiguous or contradictory wording, sign/direction conventions, presets vs moves, implicit requests, "
              "quantities, negations ('don't move the camera'), requests split across sentences, misleading "
              "object text, mismatch between prompt and the actual motion. Each case must have ONE defensible "
              "expected result a film student would agree with, expressible with the grader keys. Propose 8 new "
              "cases that are NOT near-duplicates of existing ones.\n\n" + json.dumps(brief, indent=1, default=str))
    gate = ClaudeGate("critic", run_cap_usd=1.0)
    resp = gate.create(purpose="critic_cases", max_tokens=16000, effort="high",
                       messages=[{"role": "user", "content": prompt}],
                       output_config={"format": {"type": "json_schema", "schema": SCHEMA}})
    if resp.stop_reason in ("refusal", "max_tokens"):
        raise SystemExit(f"critic stopped: {resp.stop_reason}")
    out = json.loads(text_of(resp))
    path = ROOT / "eval/critic_proposals.json"
    path.write_text(json.dumps({"from_run": str(run_dir), "cost_usd": round(gate.run_spent, 4),
                                "request_id": getattr(resp, "_request_id", None), **out}, indent=1,
                               ensure_ascii=False))
    for c in out["cases"]:
        print(f"- {c['id']} [{c['base'].split('/')[-1]}] {c['prompt']}\n    {c['case_json']}\n    why: "
              f"{c['failure_hypothesis']}")
    print(f"cost ${gate.run_spent:.4f} -> {path}")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
