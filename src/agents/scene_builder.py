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
from src.agents.asset_generation import VEHICLES
from src.agents.motion import Timeline, q_rotate, timeline_to_json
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


def _euler_xyz_matrix(deg):
    import numpy as np
    rx, ry, rz = [math.radians(a) for a in deg]
    cx, sx, cy, sy, cz, sz = math.cos(rx), math.sin(rx), math.cos(ry), math.sin(ry), math.cos(rz), math.sin(rz)
    Rx = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]])
    Ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    Rz = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]])
    return Rz @ Ry @ Rx


def _tilt_to_up(u):
    """Minimal rotation taking unit vector u to +Z (tilt only, no yaw)."""
    import numpy as np
    u = np.asarray(u, float) / np.linalg.norm(u)
    c = float(np.clip(u[2], -1, 1))
    tilt = math.degrees(math.acos(c))
    if tilt < 0.3:
        return np.eye(3), tilt
    axis = np.cross(u, [0, 0, 1.0]); axis /= np.linalg.norm(axis)
    a = math.radians(tilt)
    K = np.array([[0, -axis[2], axis[1]], [axis[2], 0, -axis[0]], [-axis[1], axis[0], 0]])
    return np.eye(3) + math.sin(a) * K + (1 - math.cos(a)) * K @ K, tilt


def ground_align(V, faces=None, max_tilt_deg: float = 25.0):
    """Tilt correction so the object rests upright on the ground.

    Single-image reconstructions inherit a tilt from the input view's elevation
    (measured 10-19 deg for our assets). Primary method: the physically stable
    resting pose (convex-hull facet, trimesh.poses.compute_stable_poses) that is
    nearest to upright; only its tilt component is applied (facing preserved).
    Fallback: plane fit to the lowest vertices.
    """
    import numpy as np
    method = "none"
    if faces is not None:
        try:
            import trimesh
            m = trimesh.Trimesh(vertices=V, faces=faces, process=False)
            T, _ = trimesh.poses.compute_stable_poses(m, n_samples=1, threshold=0.0)
            best = None
            for t in T:
                u = t[:3, :3].T @ np.array([0, 0, 1.0])     # original direction that becomes up
                tilt = math.degrees(math.acos(np.clip(u[2], -1, 1)))
                if best is None or tilt < best[0]:
                    best = (tilt, u)
            if best and best[0] <= max_tilt_deg:
                R, tilt = _tilt_to_up(best[1])
                return R, tilt, "stable_pose"
            method = "stable_pose_rejected"
        except Exception:  # noqa: BLE001
            method = "stable_pose_failed"
    z = V[:, 2]
    lo = V[z < z.min() + 0.04 * (z.max() - z.min())]
    if len(lo) < 20:
        return np.eye(3), 0.0, method
    _, _, vt = np.linalg.svd(lo - lo.mean(0), full_matrices=False)
    n = vt[2] if vt[2][2] > 0 else -vt[2]
    R, tilt = _tilt_to_up(n)
    if tilt > max_tilt_deg:
        return np.eye(3), 0.0, method + "+plane_rejected"
    return R, tilt, method + "+plane_fit"


def heading_align(V):
    """Yaw that puts a vehicle's long horizontal axis on local Y with its nose at -Y.

    The image prompt asks for a front three-quarter view, so after the axis fix the
    nose is the end of the long axis lying towards the camera side (more negative y).
    """
    import numpy as np
    xy = V[:, :2] - V[:, :2].mean(0)
    _, _, vt = np.linalg.svd(xy, full_matrices=False)
    u = vt[0]                                    # long axis direction
    s = xy @ u
    lo, hi = s < np.quantile(s, 0.1), s > np.quantile(s, 0.9)
    if V[hi, 1].mean() > V[lo, 1].mean():        # make +u point to the nose
        u = -u
    # rotate u onto (0, -1)
    ang = math.atan2(-1.0, 0.0) - math.atan2(u[1], u[0])
    c, s_ = math.cos(ang), math.sin(ang)
    return np.array([[c, -s_, 0], [s_, c, 0], [0, 0, 1.0]]), math.degrees(ang)


def mesh_dims(path: str, axis_fix_deg, size_m: float, vehicle: bool = False) -> dict:
    """Measure a mesh after axis fix + ground alignment (+ vehicle heading); returns dims and matrix."""
    import numpy as np
    import trimesh
    m = trimesh.load(path, force="mesh", process=False)
    R0 = _euler_xyz_matrix(axis_fix_deg)
    V = np.asarray(m.vertices) @ R0.T
    Ra, tilt, how = ground_align(V, np.asarray(m.faces))
    V = V @ Ra.T
    heading = None
    if vehicle:
        Rh, heading = heading_align(V)
        V = V @ Rh.T
        Ra = Rh @ Ra
    ext = V.max(0) - V.min(0)
    s = size_m / float(max(ext.max(), 1e-9))
    return {"dims": tuple(float(x) for x in ext * s), "matrix": (Ra @ R0).round(6).tolist(),
            "tilt_corrected_deg": round(tilt, 2), "align_method": how,
            "heading_yaw_deg": None if heading is None else round(heading, 1)}


def _box_extent(fr: dict, dim) -> tuple:
    """World-space extent (xs, ys, zs) of an object's box at one timeline frame.

    Upright objects use a yaw-invariant square footprint (as before). When the object is tilted
    (pitch/roll, e.g. a flip), the box corners are rotated by the frame's quaternion, so an
    upside-down actor is not treated as extending upwards from its feet.
    """
    x, y, z = fr["location"]
    dx, dy, dz = dim
    r = max(dx, dy) / 2
    q = fr.get("quat") or (1.0, 0.0, 0.0, 0.0)
    if abs(q[1]) < 1e-3 and abs(q[2]) < 1e-3:
        return [x - r, x + r], [y - r, y + r], [z, z + dz]
    pts = [q_rotate(q, (a, b, c)) for a in (-r, r) for b in (-r, r) for c in (0.0, dz)]
    return ([x + p[0] for p in pts], [y + p[1] for p in pts], [z + p[2] for p in pts])


class SceneBuilderAgent(Agent):
    name = "scene_builder"
    role = "Normalize assets, solve spatial layout, configure camera/lights, run Blender"
    uses_llm = False
    allowed_tools = frozenset({"measure_mesh", "run_blender", "load_learned_rig"})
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
                    mm = self.tool("measure_mesh", a["mesh_path"], axis_fix, o.size_m,
                                   vehicle=o.category.lower() in VEHICLES)
                    if o.rigging and "load_learned_rig" in self.allowed_tools:
                        try:
                            npz = self.tool("load_learned_rig", a["mesh_path"], o.id)
                            if npz:
                                entry.update(rig="unirig", rig_npz=str(npz))
                                self.logger.log(self.name, "learned_rig", msg=f"{o.id}: UniRig skeleton + skin")
                            else:
                                self.fallback(f"{o.id}: no learned rig cached; procedural rig used")
                        except Exception as e:  # noqa: BLE001
                            self.fallback(f"{o.id}: learned rig unusable ({e}); procedural rig used")
                    entry.update(source="mesh", mesh_path=a["mesh_path"], axis_fix_deg=axis_fix,
                                 orient_matrix=mm["matrix"], tilt_corrected_deg=mm["tilt_corrected_deg"],
                                 align_method=mm["align_method"], heading_yaw_deg=mm["heading_yaw_deg"])
                    dims[o.id] = mm["dims"]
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
            for fr in frames:
                ex, ey, ez = _box_extent(fr, dims[oid])
                xs += ex; ys += ey; zs += ez
        c = [(min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, (min(zs) + max(zs)) / 2]
        half = [(max(xs) - min(xs)) / 2, (max(ys) - min(ys)) / 2, (max(zs) - min(zs)) / 2]
        R = max(math.sqrt(sum(h * h for h in half)), 0.75)
        lens = 35.0
        w, h = spec.resolution
        hfov = 2 * math.atan(18.0 / lens)
        vfov = 2 * math.atan(math.tan(hfov / 2) * h / w) if w >= h else hfov
        d = CAMERA_DIRS[spec.camera.preset]
        n = math.sqrt(sum(x * x for x in d))
        corners = [(x, y, z) for x in (min(xs), max(xs)) for y in (min(ys), max(ys)) for z in (min(zs), max(zs))]

        def fit_dir(dvec, pts, centre):
            """Camera distance that frames ``pts`` seen from direction ``dvec`` (scene -> camera)."""
            nn = math.sqrt(sum(x * x for x in dvec))
            fwd = [-dvec[i] / nn for i in range(3)]
            right = [fwd[1], -fwd[0], 0.0]
            rn = math.hypot(right[0], right[1]) or 1.0
            right = [right[0] / rn, right[1] / rn, 0.0]
            up = [right[1] * fwd[2] - right[2] * fwd[1], right[2] * fwd[0] - right[0] * fwd[2],
                  right[0] * fwd[1] - right[1] * fwd[0]]
            hw = max(abs(sum((q[i] - centre[i]) * right[i] for i in range(3))) for q in pts)
            hh = max(abs(sum((q[i] - centre[i]) * up[i] for i in range(3))) for q in pts)
            dp = max(abs(sum((q[i] - centre[i]) * fwd[i] for i in range(3))) for q in pts)
            return max(hw / math.tan(hfov / 2), hh / math.tan(vfov / 2), 1.2) * 1.12 + dp

        static_fit = fit = fit_dir(d, corners, c)
        # tracking camera: per-frame object envelope, smoothed centroid path
        ids = list(tl.frames)
        track_fit, cents, per_corners = 0.0, [], []
        for k in range(tl.n_frames):
            px, py, pz = [], [], []
            for oid in ids:
                ex, ey, ez = _box_extent(tl.frames[oid][k], dims[oid])
                px += ex; py += ey; pz += ez
            cs_c = [(min(px) + max(px)) / 2, (min(py) + max(py)) / 2, (min(pz) + max(pz)) / 2]
            cc = [(x, y, z) for x in (min(px), max(px)) for y in (min(py), max(py)) for z in (min(pz), max(pz))]
            track_fit = max(track_fit, fit_dir(d, cc, cs_c))
            cents.append(cs_c)
            per_corners.append(cc)
        win = max(1, spec.fps // 2)
        smooth = []
        for k in range(len(cents)):
            lo, hi = max(0, k - win), min(len(cents), k + win + 1)
            smooth.append([sum(cents[j][i] for j in range(lo, hi)) / (hi - lo) for i in range(3)])
        move = spec.camera.move.value if spec.camera.move else None
        drift = max(math.dist(cents[0], q) for q in cents) if cents else 0.0
        auto_track = not spec.camera.distance_m and (track_fit * 1.25 < fit or drift > 0.15 * fit)
        mode = "tracking" if (move == "track" or (move is None and auto_track)) else "static"
        if mode == "tracking":
            cents = smooth
            fit = track_fit * 1.08
        dist = spec.camera.distance_m or fit
        target = [c[0], c[1], c[2] * 0.8]
        if spec.camera.look_at:
            first = tl.frames[spec.camera.look_at][0]["location"]
            target = [first[0], first[1], first[2] + dims[spec.camera.look_at][2] / 2]
        loc = [target[i] + d[i] / n * dist for i in range(3)]
        cam = {"location": [round(v, 4) for v in loc], "target": [round(v, 4) for v in target],
               "lens": lens, "fit_radius": round(R, 3), "preset": spec.camera.preset.value,
               "mode": mode, "distance": round(dist, 3), "move": move or ("track" if mode == "tracking" else "static"),
               "move_source": "spec" if move else "auto"}
        step = max(1, spec.fps // 6)
        key_frames = list(range(0, tl.n_frames, step)) + [tl.n_frames - 1]
        if mode == "tracking":
            keys = []
            for k in key_frames:
                t_ = [cents[k][0], cents[k][1], cents[k][2] * 0.8]
                keys.append({"frame": k + 1, "target": [round(v, 4) for v in t_],
                             "location": [round(t_[i] + d[i] / n * dist, 4) for i in range(3)]})
            cam["track_keys"] = keys
            cam["location"], cam["target"] = keys[0]["location"], keys[0]["target"]
        elif move in ("orbit", "dolly_in", "dolly_out", "crane", "pan"):
            cam.update(self._camera_move(move, spec, d, target, corners, c, static_fit, smooth,
                                         key_frames, fit_dir, per_corners, bool(spec.camera.look_at)))
        if spec.camera.follow and spec.camera.look_at and "track_keys" not in cam:
            oid = spec.camera.look_at
            keys = []
            for fr in tl.frames[oid][:: max(1, spec.fps // 4)]:
                x, y, z = fr["location"]
                keys.append({"frame": fr["frame"], "location": [
                    target[0] * 0.5 + x * 0.5, target[1] * 0.5 + y * 0.5, target[2]]})
            cam["target_keys"] = keys
        return cam

    @staticmethod
    def _camera_move(move, spec, d, target, corners, centre, static_fit, smooth, key_frames, fit_dir,
                     per_corners=None, fixed_target=False) -> dict:
        """Procedural camera moves.

        Orbit and crane follow the action: the aim point is the smoothed action centroid at each
        key, and the single distance is the smallest that frames every key's own envelope
        (all objects at that moment) seen from that key's direction. So framing holds at every
        key, without paying for the whole clip's envelope from every angle.
        """
        follow = per_corners is not None and not fixed_target

        def aim(k):
            return [smooth[k][0], smooth[k][1], smooth[k][2] * 0.8] if follow else target

        def need(u, k):
            return fit_dir(u, per_corners[k], aim(k)) if follow else fit_dir(u, corners, centre)
        N = max(1, len(smooth) - 1)
        hlen = math.hypot(d[0], d[1])
        az0 = math.atan2(d[1], d[0])
        el0 = math.atan2(d[2], hlen)

        def ease(p):
            p = min(max(p, 0.0), 1.0)
            return p * p * (3 - 2 * p)

        def unit(az, el):
            return [math.cos(el) * math.cos(az), math.cos(el) * math.sin(az), math.sin(el)]

        info = {"mode": "move"}
        if move == "orbit":
            sweep = math.radians(spec.camera.move_angle_deg if spec.camera.move_angle_deg is not None else 90.0)
            dirs_by = {k: unit(az0 + sweep * ease(k / N), el0) for k in key_frames}
            dist = max(need(u, k) for k, u in dirs_by.items())
            pose = lambda k: ([aim(k)[i] + dirs_by[k][i] * dist for i in range(3)], aim(k))  # noqa: E731
            info.update(planned={"sweep_deg": round(math.degrees(sweep), 2), "distance": round(dist, 3),
                                 "follows_action": follow})
        elif move in ("dolly_in", "dolly_out"):
            u = unit(az0, el0)
            far, near = static_fit * 1.6, static_fit
            a, b = (far, near) if move == "dolly_in" else (near, far)
            dists = {k: a + (b - a) * ease(k / N) for k in key_frames}
            pose = lambda k: ([target[i] + u[i] * dists[k] for i in range(3)], target)  # noqa: E731
            info.update(planned={"start_distance": round(a, 3), "end_distance": round(b, 3)})
        elif move == "crane":
            lo, hi = math.radians(6.0), math.radians(55.0)
            dirs_by = {k: unit(az0, lo + (hi - lo) * ease(k / N)) for k in key_frames}
            dist = max(need(u, k) for k, u in dirs_by.items())
            pose = lambda k: ([aim(k)[i] + dirs_by[k][i] * dist for i in range(3)], aim(k))  # noqa: E731
            info.update(planned={"start_elevation_deg": 6.0, "end_elevation_deg": 55.0, "distance": round(dist, 3),
                                 "follows_action": follow})
        else:  # pan: fixed position (frames the whole envelope), aim follows the smoothed action centroid
            u = unit(az0, el0)
            loc = [target[i] + u[i] * static_fit for i in range(3)]
            pose = lambda k: (loc, [smooth[k][0], smooth[k][1], smooth[k][2] * 0.8])  # noqa: E731
            info.update(planned={"distance": round(static_fit, 3)})
        keys = []
        for k in key_frames:
            L, T = pose(k)
            keys.append({"frame": k + 1, "location": [round(v, 4) for v in L], "target": [round(v, 4) for v in T]})
        info["track_keys"] = keys
        info["location"], info["target"] = keys[0]["location"], keys[0]["target"]
        info["distance"] = round(math.dist(keys[0]["location"], keys[0]["target"]), 3)
        return info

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


def load_learned_rig(mesh_path: str, object_id: str):
    """Tool: Blender-ready UniRig rig for a mesh, or None if none is cached."""
    from src.agents.rigging import RIG_DIR, find_rig, prepare_rig_for_blender
    r = find_rig(mesh_path)
    if not r:
        return None
    return prepare_rig_for_blender(r, RIG_DIR / "blender" / f"{object_id}_{r['job_id']}.npz")
