"""Repeat the LLM semantic judge N times on existing run outputs (no re-render) to
measure judge agreement. Usage: python scripts/judge_repeat.py N run_dir [run_dir ...]"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.agents.verification import vlm_judge  # noqa: E402
from src.schemas.scene import SceneSpec  # noqa: E402
from src.utils.openai_client import BillingGate  # noqa: E402

n = int(sys.argv[1])
gate = BillingGate(allow=True, budget_usd=2.0, max_images=8)
out = {}
for d in map(Path, sys.argv[2:]):
    spec = SceneSpec.model_validate_json((d / "scene_spec.json").read_text())
    tl = json.loads((d / "build_plan.json").read_text())["timeline"]
    ev = [e["time"] for e in tl["events"] if e.get("sound") or e["type"] == "contact"]
    runs = []
    for i in range(n):
        v = vlm_judge(spec, d / "final.mp4", gate, ev)
        runs.append({"overall": v["overall_matches_prompt"],
                     "criteria": [(c["criterion"][:70], getattr(c["verdict"], "value", c["verdict"])) for c in v["criteria"]]})
        print(d.name, i, v["overall_matches_prompt"], [r[1] for r in runs[-1]["criteria"]], flush=True)
    out[d.name] = {"prompt": spec.prompt, "runs": runs,
                   "overall_true": sum(r["overall"] for r in runs), "n": n}
Path("docs/evidence/judge_repeat.json").write_text(json.dumps(out, indent=2))
print(json.dumps({k: f"{v['overall_true']}/{v['n']}" for k, v in out.items()}))
