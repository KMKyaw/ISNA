"""Render cached TripoSR meshes from three angles next to their OpenAI source images.

Usage: .venv/bin/python scripts/render_views.py name [name ...]
       (name = object name prefix in assets/meshes/index.json, e.g. wooden_chair car)
Outputs: docs/evidence/views/<name>_{front34,side,back34}.png and <name>_image.png
"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from config import settings  # noqa: E402
from src.agents.asset_generation import VEHICLES  # noqa: E402
from src.agents.reconstruction import TRIPOSR_AXIS_FIX  # noqa: E402
from src.agents.scene_builder import mesh_dims  # noqa: E402

VIEWS = [{"tag": "front34", "azimuth_deg": -35, "elevation_deg": 18},
         {"tag": "side", "azimuth_deg": 90, "elevation_deg": 12},
         {"tag": "back34", "azimuth_deg": 145, "elevation_deg": 22}]


def main(names):
    out = ROOT / "docs" / "evidence" / "views"
    out.mkdir(parents=True, exist_ok=True)
    idx = json.loads((settings.MESHES_DIR / "index.json").read_text())
    jobs = []
    for name in names:
        entries = [v for v in idx.values() if v["asset_id"].rsplit("_", 1)[0] == name]
        if not entries:
            raise SystemExit(f"no cached mesh for {name}")
        e = entries[-1]
        category = "vehicle" if name in ("car", "green_truck") else name
        mm = mesh_dims(e["mesh_ply"], TRIPOSR_AXIS_FIX, 1.0, vehicle=category in VEHICLES)
        rgba = Path(e["source_image"]).with_name("rgba.png")
        shutil.copy(rgba, out / f"{name}_image.png")
        jobs.append({"name": name, "mesh_path": e["mesh_ply"], "orient_matrix": mm["matrix"],
                     "out_dir": str(out), "views": VIEWS, "resolution": [1194, 708],
                     "source": {"asset_id": e["asset_id"], "job_id": e["job_id"], "faces": e["faces"],
                                "image": str(rgba)}})
    jp = out / "jobs.json"
    jp.write_text(json.dumps(jobs, indent=2))
    subprocess.run([settings.BLENDER_BIN, "-b", "--factory-startup", "--python-exit-code", "1",
                    "-P", str(ROOT / "src" / "blender" / "render_views.py"), "--", str(jp)],
                   check=True, capture_output=True, text=True, timeout=1200)
    print((out / "jobs_report.json").read_text())


if __name__ == "__main__":
    main(sys.argv[1:])
