"""Agent 3 - Reconstruction (tool agent; runs TripoSR on Kaggle GPUs).

Fallback ladder (every step is recorded, never silently substituted):
  L1  submit new images to Kaggle (TripoSR) and download meshes
  L2  reuse a cached TripoSR mesh for the identical input image (sha256)
  L3  legitimate pre-existing mesh from assets/library/<category>.(obj|ply|glb)
  L4  procedural Blender primitive (handled by the Scene Builder)
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from config import settings
from src.cloud.kaggle_runner import sha256
from src.utils.agent_base import Agent

MESH_INDEX = settings.MESHES_DIR / "index.json"
# TripoSR's output frame -> our frame (Z up, object front facing -Y / camera).
# TripoSR renders azimuth 0 (= the input view) from +X, so the visible front faces +X;
# rotate -90 deg about Z so it faces our camera side (-Y). Verified visually (docs/evidence).
TRIPOSR_AXIS_FIX = [0.0, 0.0, -90.0]


def _load() -> dict:
    return json.loads(MESH_INDEX.read_text()) if MESH_INDEX.exists() else {}


def _save(d: dict) -> None:
    MESH_INDEX.parent.mkdir(parents=True, exist_ok=True)
    MESH_INDEX.write_text(json.dumps(d, indent=2))


def register_job_outputs(job_result: dict, images: dict[str, str]) -> int:
    """Add verified meshes of a finished Kaggle job to the cache index."""
    idx = _load()
    n = 0
    for aid, a in job_result.get("verified_assets", {}).items():
        if not a.get("valid"):
            continue
        h = a["kaggle_item"]["input_sha256"]
        idx[h] = {"asset_id": aid, "mesh_obj": a["mesh_obj"], "mesh_ply": a["mesh_ply"],
                  "mesh_glb": a["mesh_glb"], "faces": a["faces"], "extents": a["extents"],
                  "job_id": job_result["job_id"], "kaggle_item": a["kaggle_item"],
                  "source_image": images.get(aid), "model": "TripoSR (stabilityai/TripoSR)",
                  "backend": f"Kaggle {job_result.get('report', {}).get('gpu')}",
                  "registered": time.strftime("%Y-%m-%d %H:%M:%S")}
        n += 1
    _save(idx)
    return n


class ReconstructionAgent(Agent):
    name = "reconstruction"
    role = "Turn generated object images into 3D meshes (TripoSR) and rig characters (UniRig) on Kaggle GPUs"
    uses_llm = False
    allowed_tools = frozenset({"kaggle_check", "kaggle_run_job", "kaggle_rig_job"})
    max_attempts = 1
    timeout_s = settings.KAGGLE_JOB_TIMEOUT_S + 1200

    def run(self, payload: dict) -> dict:
        images: dict = payload["images"]           # object id -> asset-generation entry
        categories: dict = payload.get("categories", {})
        allow_kaggle: bool = payload.get("allow_kaggle", True)
        idx = _load()
        results, todo = {}, []
        for oid, img in images.items():
            h = sha256(Path(img["recon_input"]))
            if h in idx and Path(idx[h]["mesh_ply"]).exists():
                results[oid] = {**idx[h], "mesh_path": idx[h]["mesh_ply"], "axis_fix_deg": TRIPOSR_AXIS_FIX,
                                "provenance": "triposr_kaggle_cached", "level": "L2_cached_reconstruction"}
                self.logger.log(self.name, "cache_hit", msg=f"{oid} <- job {idx[h]['job_id']}")
            else:
                todo.append((oid, img, h))
        if todo and allow_kaggle:
            try:
                acc = self.tool("kaggle_check")
                self.metric("kaggle_access", acc)
                if acc.get("gpu_remaining_h", 1.0) < 0.5:
                    raise RuntimeError(f"insufficient Kaggle GPU quota: {acc.get('gpu_remaining_h')}h")
                items = [{"asset_id": f"{oid}_{img['key']}", "path": img["recon_input"]} for oid, img, _ in todo]
                jr = self.tool("kaggle_run_job", items)
                jrd = jr.__dict__
                (settings.MESHES_DIR / "kaggle_jobs").mkdir(parents=True, exist_ok=True)
                (settings.MESHES_DIR / "kaggle_jobs" / f"{jr.job_id}_result.json").write_text(
                    json.dumps(jrd, indent=2, default=str))
                self.metric("kaggle_job", {k: jrd[k] for k in ("job_id", "status", "seconds", "errors")})
                for e in jr.errors:
                    self.error(f"kaggle: {e}")
                register_job_outputs(jrd, {f"{oid}_{img['key']}": img["image"] for oid, img, _ in todo})
                idx = _load()
            except Exception as e:  # noqa: BLE001
                self.error(f"kaggle job failed: {type(e).__name__}: {e}")
        for oid, img, h in todo:
            if h in idx and Path(idx[h]["mesh_ply"]).exists():
                results[oid] = {**idx[h], "mesh_path": idx[h]["mesh_ply"], "axis_fix_deg": TRIPOSR_AXIS_FIX,
                                "provenance": "triposr_kaggle", "level": "L1_full_pipeline"}
                continue
            lib = [p for ext in ("ply", "obj", "glb")
                   for p in [settings.PRIMITIVE_LIBRARY / f"{categories.get(oid, '')}.{ext}"] if p.exists()]
            if lib:
                results[oid] = {"mesh_path": str(lib[0]), "axis_fix_deg": [0, 0, 0],
                                "provenance": "existing_library_mesh", "level": "L3_existing_mesh"}
                self.fallback(f"{oid}: reconstruction unavailable -> library mesh {lib[0].name}")
            else:
                self.fallback(f"{oid}: reconstruction unavailable -> procedural primitive (L4)")
        # learned rigging (UniRig on Kaggle) for objects the planner flagged for rigging
        rig_ids = [oid for oid in payload.get("rig_objects", []) if oid in results]
        if rig_ids and "kaggle_rig_job" in self.allowed_tools:
            from src.agents.rigging import find_rig
            todo_rig = [oid for oid in rig_ids if not find_rig(results[oid]["mesh_path"])]
            for oid in rig_ids:
                if oid not in todo_rig:
                    self.logger.log(self.name, "rig_cache_hit", msg=oid)
            if todo_rig and allow_kaggle:
                try:
                    from src.agents.asset_generation import VEHICLES
                    from src.agents.scene_builder import mesh_dims
                    # same orientation the Scene Builder applies, so rig and mesh agree
                    items = [{"asset_id": oid, "mesh_path": results[oid]["mesh_path"],
                              "orient_matrix": mesh_dims(results[oid]["mesh_path"], results[oid]["axis_fix_deg"], 1.0,
                                                         vehicle=categories.get(oid, "").lower() in VEHICLES)["matrix"]}
                             for oid in todo_rig]
                    jr = self.tool("kaggle_rig_job", items)
                    self.metric("rig_job", {"job_id": jr.job_id, "status": jr.status, "seconds": jr.seconds,
                                            "errors": jr.errors})
                    for oid in todo_rig:
                        if not find_rig(results[oid]["mesh_path"]):
                            self.fallback(f"{oid}: UniRig rigging failed; procedural rig will be used")
                except Exception as e:  # noqa: BLE001
                    self.fallback(f"rigging job failed ({type(e).__name__}: {e}); procedural rig will be used")
            elif todo_rig:
                self.fallback(f"{todo_rig}: no cached learned rig and Kaggle disabled; procedural rig will be used")
            for oid in rig_ids:
                results[oid]["learned_rig"] = bool(find_rig(results[oid]["mesh_path"]))
        return results
