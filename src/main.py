"""CLI entry point.

Examples
--------
  # full pipeline (billable OpenAI calls + Kaggle GPU), with LLM semantic judge
  python -m src.main --prompt "A robot approaches a ball and kicks it." --allow-billable --judge

  # offline: reuse cached images/meshes only, no paid calls
  python -m src.main --spec scenes/baseline_ball_cube.json --no-kaggle
"""
from __future__ import annotations

import argparse
import json

from src.orchestrator import Orchestrator


def main() -> None:
    ap = argparse.ArgumentParser(description="Agentic 3D audiovisual scene generation")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--prompt", help="natural-language scene description")
    g.add_argument("--spec", help="path to an existing scene JSON (skips the planner)")
    ap.add_argument("--name", default=None, help="run name suffix for the output folder")
    ap.add_argument("--allow-billable", action="store_true",
                    help="authorize OpenAI API calls (planner/images/judge) for this run")
    ap.add_argument("--budget", type=float, default=2.0, help="cumulative USD budget cap (estimate)")
    ap.add_argument("--max-images", type=int, default=8, help="cumulative image generation cap")
    ap.add_argument("--no-kaggle", action="store_true", help="never submit Kaggle jobs (cache/fallback only)")
    ap.add_argument("--judge", action="store_true", help="LLM vision judge for semantic checks (billable)")
    ap.add_argument("--allow-claude", action="store_true",
                    help="authorize Claude API calls (motion code, camera agent); capped by CLAUDE_BUDGET_USD")
    ap.add_argument("--camera-agent", action="store_true", help="let the Claude camera agent choose the camera")
    ap.add_argument("--preview-only", action="store_true", help="render only the preview still")
    a = ap.parse_args()
    orch = Orchestrator(allow_billable=a.allow_billable, allow_kaggle=not a.no_kaggle,
                        budget_usd=a.budget, max_images=a.max_images, semantic_judge=a.judge,
                        render_animation=not a.preview_only, allow_claude=a.allow_claude,
                        camera_agent=a.camera_agent)
    s = orch.run(prompt=a.prompt, spec_path=a.spec, run_name=a.name)
    print(json.dumps({"output_dir": s["output_dir"], "final_mp4": s["final_mp4"],
                      "verification": (s.get("verification") or {}).get("summary"),
                      "fallbacks": s["fallback_levels"], "aborted": s["aborted"]}, indent=2))


if __name__ == "__main__":
    main()
