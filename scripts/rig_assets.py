"""Rig cached TripoSR meshes with UniRig on Kaggle.

Usage: .venv/bin/python scripts/rig_assets.py robot [name ...]
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from config import settings  # noqa: E402
from src.agents.reconstruction import TRIPOSR_AXIS_FIX  # noqa: E402
from src.agents.rigging import run_rig_job  # noqa: E402
from src.agents.scene_builder import mesh_dims  # noqa: E402

idx = json.loads((settings.MESHES_DIR / "index.json").read_text())
items = []
for name in sys.argv[1:]:
    e = [v for v in idx.values() if v["asset_id"].rsplit("_", 1)[0] == name][-1]
    mm = mesh_dims(e["mesh_ply"], TRIPOSR_AXIS_FIX, 1.0)
    items.append({"asset_id": name, "mesh_path": e["mesh_ply"], "orient_matrix": mm["matrix"]})
res = run_rig_job(items, log=lambda m: print("[rig]", m, flush=True))
print(json.dumps({"job_id": res.job_id, "status": res.status, "seconds": res.seconds, "errors": res.errors,
                  "assets": res.verified_assets}, indent=1, default=str))
