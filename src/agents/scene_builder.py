"""Agent 4 - Scene Builder (deterministic tool agent, no LLM).

Stage "layout": measure asset bounding boxes, normalize scale, solve the
scene-graph layout, choose camera + lighting and assemble a data-only build
plan. Stage "render": execute the plan inside Blender (subprocess, timeout)
and collect the Blender ground-truth report.
"""
from __future__ import annotations

import json
import math
import subprocess
import time
from pathlib import Path

from config import settings
from src.agents.layout import solve_layout
from src.agents.motion import Timeline, timeline_to_json
from src.schemas.scene import CameraPreset, PrimitiveShape, SceneSpec
from src.utils.agent_base import Agent

CATEGORY_SHAPES = {
    "ball": PrimitiveShape.sphere, "sphere": PrimitiveShape.sphere, "planet": PrimitiveShape.sphere,
    "cube": PrimitiveShape.cube, "box": PrimitiveShape.cube, "crate": PrimitiveShape.cube,
    "table": PrimitiveShape.cylinder, "can": PrimitiveShape.cylinder, "robot": PrimitiveShape.capsule,
    "person": PrimitiveShape.capsule, "character": PrimitiveShape.capsule, "tree": PrimitiveShape.cone,
}
PRIMITIVE_ASPECT = {   # (x, y, z) relative to size_m
    PrimitiveShape.cube: (1.0, 1.0, 1.0),
    PrimitiveShape.sphere: (1.0, 1.0, 1.0),
    PrimitiveShape.cylinder: (1.0, 1.0, 0.75),
    PrimitiveShape.cone: (0.7, 0.7, 1.0),
    PrimitiveShape.capsule: (0.55, 0.45, 1.0),
}
CAMERA_DIRS = {
    CameraPreset.front: (0.0, -1.0, 0.35),
    CameraPreset.three_quarter: (0.5, -1.0, 0.5),
    CameraPreset.side: (1.0, -0.15, 0.35),
    CameraPreset.top: (0.05, -0.35, 1.0),
}


def mesh_dims(path: str, axis_fix_deg, size_m: float) -> tuple[float, float, float]:
    import numpy as np
    import trimesh
    m = trimesh.load(path, force="mesh", process=False)
    rx, ry, rz = [math.radians(a) for a in axis_fix_deg]
    R = (trimesh.transformations.rotation_matrix(rz, [0, 0, 1])
         @ trimesh.transformations.rotation_matrix(ry, [0, 1, 0])
         @ trimesh.transformations.rotation_matrix(rx, [1, 0, 0]))
    v = trimesh.transform_points(np.asarray(m.vertices), R)
    ext = v.max(0) - v.min(0)
    s = size_m / float(max(ext.max(), 1e-9))
    return tuple(float(x) for x in ext * s)


class SceneBuilderAgent(Agent):
    name = "scene_builder"
    role = "Normalize assets, solve spatial layout, configure camera/lights, run Blender"
    uses_llm = False
    allowed_tools = frozenset({"measure_mesh", "run_blender"})
    max_attempts = 1
    timeout_s = settings.BLENDER_TIMEOUT_S + 60

    # ---------------------------------------------------------------- layout
    def layout(self, spec: SceneSpec, assets: dict) -> dict:
        dims, objs = {}, []
        for o in spec.objects:
            a = assets.get(o.id, {})
            entry = {"id": o.id, "size_m": o.size_m, "color": list(o.color) if o.color else None,
                     "provenance": a.get("provenance", "procedural_primitive"),
                     "rig": bool(o.rigging)}
            if a.get("mesh_path"):
                axis_fix = a.get("axis_fix_deg", [0, 0, 0])
                try:
                    d = self.tool("measure_mesh", a["mesh_path"], axis_fix, o.size_m)
                    entry.update(source="mesh", mesh_path=a["mesh_path"], axis_fix_deg=axis_fix)
                    dims[o.id] = d
                except Exception as e:  # noqa: BLE001
                    self.fallback(f"{o.id}: mesh unreadable ({e}); procedural primitive used")
                    entry["provenance"] = "procedural_primitive"
            if o.id not in dims:
                shape = o.primitive_fallback
                if shape == PrimitiveShape.cube and o.category.lower() in CATEGORY_SHAPES:
                    shape = CATEGORY_SHAPES[o.category.lower()]
                asp = PRIMITIVE_ASPECT[shape]
                d = tuple(o.size_m * k for k in asp)
                dims[o.id] = d
                entry.update(source="primitive", shape=shape.value)
            entry["dims_target"] = [round(x, 4) for x in dims[o.id]]
            objs.append(entry)
        placements = solve_layout(spec, dims)
        return {"dims": dims, "placements": placements, "objects": objs}

    def camera(self, spec: SceneSpec, tl: Timeline, dims: dict) -> dict:
        xs, ys, zs = [], [], []
        for oid, frames in tl.frames.items():
            dx, dy, dz = dims[oid]
            r = max(dx, dy) / 2
            for fr in frames:
                x, y, z = fr["location"]
                xs += [x - r, x + r]; ys += [y - r, y + r]; zs += [z, z + dz]
        c = [(min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, (min(zs) + max(zs)) / 2]
        half = [(max(xs) - min(xs)) / 2, (max(ys) - min(ys)) / 2, (max(zs) - min(zs)) / 2]
        R = max(math.sqrt(sum(h * h for h in half)), 0.75)
        lens = 35.0
        w, h = spec.resolution
        hfov = 2 * math.atan(18.0 / lens)
        vfov = 2 * math.atan(math.tan(hfov / 2) * h / w) if w >= h else hfov
        dist = spec.camera.distance_m or (R / math.sin(vfov / 2)) * 0.82
        d = CAMERA_DIRS[spec.camera.preset]
        n = math.sqrt(sum(x * x for x in d))
        target = [c[0], c[1], c[2] * 0.8]
        if spec.camera.look_at:
            first = tl.frames[spec.camera.look_at][0]["location"]
            target = [first[0], first[1], first[2] + dims[spec.camera.look_at][2] / 2]
        loc = [target[i] + d[i] / n * dist for i in range(3)]
        cam = {"location": [round(v, 4) for v in loc], "target": [round(v, 4) for v in target],
               "lens": lens, "fit_radius": round(R, 3), "preset": spec.camera.preset.value}
        if spec.camera.follow and spec.camera.look_at:
            oid = spec.camera.look_at
            keys = []
            for fr in tl.frames[oid][:: max(1, spec.fps // 4)]:
                x, y, z = fr["location"]
                keys.append({"frame": fr["frame"], "location": [
                    target[0] * 0.5 + x * 0.5, target[1] * 0.5 + y * 0.5, target[2]]})
            cam["target_keys"] = keys
        return cam

    def build_plan(self, spec: SceneSpec, lay: dict, tl: Timeline, out_dir: Path,
                   wav: str | None, render_animation: bool = True) -> dict:
        contact = [e for e in tl.events if e.sound]
        preview_frame = contact[0].frame if contact else max(1, tl.n_frames // 2)
        plan = {
            "scene_id": spec.scene_id, "fps": spec.fps, "n_frames": spec.n_frames,
            "resolution": list(spec.resolution), "engine": settings.RENDER_ENGINE,
            "samples": settings.RENDER_SAMPLES,
            "environment": spec.environment.model_dump(mode="json"),
            "camera": self.camera(spec, tl, lay["dims"]),
            "objects": lay["objects"],
            "timeline": timeline_to_json(tl),
            "audio": {"wav": wav},
            "preview_frame": preview_frame,
            "render_animation": render_animation,
            "outputs": {
                "blend": str(out_dir / f"{spec.scene_id}.blend"),
                "preview_png": str(out_dir / "preview.png"),
                "frames_dir": str(out_dir / "frames"),
                "report_json": str(out_dir / "blender_report.json"),
            },
        }
        return plan

    # ---------------------------------------------------------------- render
    def render(self, plan_path: Path) -> dict:
        res = self.tool("run_blender", plan_path)
        report = json.load(open(json.load(open(plan_path))["outputs"]["report_json"]))
        report["_subprocess"] = res
        for e in report.get("errors", []):
            self.fallback(f"blender: {e}")
        return report

    def run(self, payload: dict):
        stage = payload["stage"]
        if stage == "layout":
            return self.layout(payload["spec"], payload["assets"])
        if stage == "render":
            return self.render(payload["plan_path"])
        raise ValueError(stage)


def run_blender(plan_path: Path, log_path: Path | None = None) -> dict:
    if not settings.BLENDER_BIN:
        raise RuntimeError("Blender executable not found (set BLENDER_BIN)")
    script = settings.ROOT / "src" / "blender" / "build_scene.py"
    cmd = [settings.BLENDER_BIN, "-b", "--factory-startup", "--python-exit-code", "1",
           "-P", str(script), "--", str(plan_path)]
    t0 = time.time()
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=settings.BLENDER_TIMEOUT_S)
    log_path = log_path or Path(plan_path).with_name("blender_stdout.log")
    Path(log_path).write_text(p.stdout + "\n--- STDERR ---\n" + p.stderr)
    if p.returncode != 0:
        tail = (p.stdout + p.stderr)[-1500:]
        raise RuntimeError(f"Blender exited {p.returncode}: {tail}")
    return {"returncode": p.returncode, "seconds": round(time.time() - t0, 2), "log": str(log_path)}
