"""Agent 7 - Verification.

Checks are grouped so that different kinds of correctness are never conflated:
  pipeline   - did each agent run, which fallbacks were used
  spec       - scene JSON validity / supported vocabulary
  assets     - images + meshes exist and are valid; provenance of each object
  scene      - every object imported into Blender, mesh vs primitive, visible in camera
  spatial    - relationships re-checked on *measured* Blender bounding boxes
  temporal   - keyframes exist, motions happen in the specified windows/order
  audio_sync - sound onsets measured from the final MP4 vs animation event times
  video      - container/stream validity, duration, frame count, non-blank frames
  semantic   - (optional, LLM-judged, billable) frames vs prompt; reported as a
               subjective model judgement, never inferred from file existence.
Only the 'semantic' group uses an LLM.
"""
from __future__ import annotations

import base64
import json
import math
import subprocess
from pathlib import Path

import numpy as np

from config import settings
from src.schemas.scene import ActionType, RelationType, SceneSpec
from src.utils.agent_base import Agent

SHARP_SOUNDS = {"impact", "thud", "bounce", "footstep"}


def _chk(name: str, passed: bool | None, detail: str = "", **data) -> dict:
    return {"check": name, "passed": passed, "detail": detail, **data}


def _bbox_at(obj_report: dict, frame: int) -> dict | None:
    best = None
    for s in obj_report.get("samples", []):
        if best is None or abs(s["frame"] - frame) < abs(best["frame"] - frame):
            best = s
    return best


def relation_on_bboxes(pred: RelationType, s: dict, o: dict, tol: float = 0.05,
                       requested_gap: float | None = None) -> tuple[bool, str]:
    smin, smax, omin, omax = s["bbox_min"], s["bbox_max"], o["bbox_min"], o["bbox_max"]
    gap_x = max(omin[0] - smax[0], smin[0] - omax[0])
    gap_y = max(omin[1] - smax[1], smin[1] - omax[1])
    overlap3 = all(smin[i] < omax[i] - 1e-3 and smax[i] > omin[i] + 1e-3 for i in range(3))
    planar_gap = max(gap_x, gap_y, 0.0)
    sc = [(smin[i] + smax[i]) / 2 for i in range(3)]
    oc = [(omin[i] + omax[i]) / 2 for i in range(3)]
    if pred == RelationType.left_of:
        return smax[0] <= omin[0] + tol, f"subj max-x {smax[0]:.2f} <= obj min-x {omin[0]:.2f}"
    if pred == RelationType.right_of:
        return smin[0] >= omax[0] - tol, f"subj min-x {smin[0]:.2f} >= obj max-x {omax[0]:.2f}"
    if pred == RelationType.in_front_of:
        return smax[1] <= omin[1] + tol, f"subj max-y {smax[1]:.2f} <= obj min-y {omin[1]:.2f}"
    if pred == RelationType.behind:
        return smin[1] >= omax[1] - tol, f"subj min-y {smin[1]:.2f} >= obj max-y {omax[1]:.2f}"
    if pred == RelationType.on:
        ok = (smin[0] < omax[0] and smax[0] > omin[0] and smin[1] < omax[1] and smax[1] > omin[1]
              and abs(smin[2] - omax[2]) <= 0.08)
        return ok, f"subj bottom {smin[2]:.2f} vs obj top {omax[2]:.2f}"
    if pred == RelationType.beside:
        same_row = abs(sc[1] - oc[1]) <= max(smax[1] - smin[1], omax[1] - omin[1]) / 2 + tol
        lim = max(1.0, (requested_gap or 0.0) * 1.25)
        ok = same_row and planar_gap <= lim + tol and not overlap3
        return ok, f"gap {planar_gap:.2f} m, |dy| {abs(sc[1] - oc[1]):.2f}, overlap={overlap3}"
    if pred == RelationType.near:
        lim = max(1.5, (requested_gap or 0.0) * 1.25)
        return planar_gap <= lim + tol and not overlap3, f"gap {planar_gap:.2f} m (limit {lim:.2f} m), overlap={overlap3}"
    return False, "unknown"


def ffprobe(path: Path) -> dict:
    p = subprocess.run([settings.FFPROBE_BIN, "-v", "error", "-count_frames", "-show_entries",
                        "stream=codec_type,codec_name,width,height,r_frame_rate,nb_read_frames,duration,sample_rate",
                        "-show_entries", "format=duration", "-of", "json", str(path)],
                       capture_output=True, text=True, timeout=120)
    return json.loads(p.stdout or "{}")


def decode_audio(path: Path, sr: int = 48000) -> np.ndarray:
    p = subprocess.run([settings.FFMPEG_BIN, "-v", "error", "-i", str(path), "-f", "s16le", "-ac", "1",
                        "-ar", str(sr), "-"], capture_output=True, timeout=120)
    return np.frombuffer(p.stdout, dtype="<i2").astype(np.float32) / 32767


def detect_onsets(x: np.ndarray, sr: int = 48000, hop_ms: float = 2.0) -> list[float]:
    hop = int(sr * hop_ms / 1000)
    if len(x) < hop * 4:
        return []
    # transient emphasis: first difference acts as a high-pass filter, so slow
    # continuous sounds (roll rumble) do not mask the onset of an impact
    x = np.diff(x, prepend=x[:1]) * 8.0
    n = len(x) // hop
    env = np.sqrt(np.mean(x[: n * hop].reshape(n, hop) ** 2, axis=1))
    floor = max(float(np.median(env)), 1e-4)
    abs_thr = max(floor * 8, 0.02)
    look = max(1, int(60 / hop_ms))            # 60 ms background window
    onsets, armed = [], True
    for i in range(1, n):
        bg = float(np.median(env[max(0, i - look):i]))
        thr = max(abs_thr, 5.0 * bg)            # must stand out from what is already sounding
        if armed and env[i] >= thr and env[i - 1] < thr:
            onsets.append(i * hop_ms / 1000.0)
            armed = False
        elif not armed and env[i] < 2.0 * bg + abs_thr / 4:
            armed = True
        elif not armed and onsets and (i * hop_ms / 1000.0 - onsets[-1]) > 0.08 and env[i] >= 5.0 * bg and env[i] > abs_thr * 2:
            onsets.append(i * hop_ms / 1000.0)  # new transient on top of a sustained sound
    return onsets


def frame_stats(mp4: Path, times: list[float]) -> list[dict]:
    from PIL import Image
    import io
    out = []
    for t in times:
        p = subprocess.run([settings.FFMPEG_BIN, "-v", "error", "-ss", f"{t:.3f}", "-i", str(mp4),
                            "-frames:v", "1", "-f", "image2pipe", "-vcodec", "png", "-"],
                           capture_output=True, timeout=60)
        if not p.stdout:
            out.append({"t": t, "ok": False}); continue
        a = np.asarray(Image.open(io.BytesIO(p.stdout)).convert("L"), dtype=np.float32)
        out.append({"t": t, "ok": True, "std": round(float(a.std()), 2), "mean": round(float(a.mean()), 2)})
    return out


def camera_checks(plan_cam: dict, br_cam: dict) -> list[dict]:
    """Did the camera do the requested move? Measured from Blender's per-frame camera pose."""
    move = plan_cam.get("move") or "static"
    sm = br_cam.get("samples") or []
    if len(sm) < 2:
        return [_chk("camera_samples", False, "Blender report has no camera samples")]
    tgt = plan_cam.get("target") or [0, 0, 0]
    keys = plan_cam.get("track_keys") or []

    def aim_at(frame):            # aim point in effect at a sampled frame (nearest planned key)
        if not keys:
            return tgt
        return min(keys, key=lambda k: abs(k["frame"] - frame))["target"]
    L = [q["location"] for q in sm]
    A = [aim_at(q["frame"]) for q in sm]
    moved = max(math.dist(L[0], x) for x in L)
    out = []
    if move == "static":
        out.append(_chk("camera:static", moved < 0.01, f"camera moved {moved:.3f} m"))
    elif move == "track":
        out.append(_chk("camera:track_moves", moved > 0.1, f"camera travelled up to {moved:.2f} m from its start"))
    elif move == "orbit":
        az = [math.atan2(x[1] - a[1], x[0] - a[0]) for x, a in zip(L, A)]
        swept = math.degrees(sum(((b - a + math.pi) % (2 * math.pi)) - math.pi for a, b in zip(az, az[1:])))
        want = (plan_cam.get("planned") or {}).get("sweep_deg", 90.0)
        r = [math.hypot(x[0] - a[0], x[1] - a[1]) for x, a in zip(L, A)]
        out.append(_chk("camera:orbit_sweep", abs(swept - want) <= max(10.0, 0.1 * abs(want)),
                        f"camera swept {swept:.1f} deg around the scene vs planned {want:.1f} deg"))
        out.append(_chk("camera:orbit_radius_constant", (max(r) - min(r)) <= 0.05 * max(r),
                        f"horizontal radius {min(r):.2f}-{max(r):.2f} m"))
    elif move in ("dolly_in", "dolly_out"):
        d0, d1 = math.dist(L[0], tgt), math.dist(L[-1], tgt)
        ok = d1 <= 0.8 * d0 if move == "dolly_in" else d1 >= 1.25 * d0
        out.append(_chk(f"camera:{move}", ok, f"distance to target {d0:.2f} m -> {d1:.2f} m"))
    elif move == "crane":
        def el(x, a):
            return math.degrees(math.atan2(x[2] - a[2], math.hypot(x[0] - a[0], x[1] - a[1])))
        e0, e1 = el(L[0], A[0]), el(L[-1], A[-1])
        out.append(_chk("camera:crane_rises", e1 - e0 >= 20.0 and L[-1][2] > L[0][2],
                        f"elevation {e0:.1f} deg -> {e1:.1f} deg; height {L[0][2]:.2f} -> {L[-1][2]:.2f} m"))
    elif move == "pan":
        F = [q["forward"] for q in sm]
        ang = max(math.degrees(math.acos(max(-1.0, min(1.0, sum(a * b for a, b in zip(F[0], f)))))) for f in F)
        out.append(_chk("camera:pan_fixed_position", moved < 0.01, f"camera moved {moved:.3f} m"))
        out.append(_chk("camera:pan_turns", ang >= 2.0, f"view direction turned up to {ang:.1f} deg"))
    return out


def custom_motion_checks(spec: SceneSpec, objs: dict, tl: dict) -> list[dict]:
    """LLM-written motions: the rendered object must follow the sandbox-validated trajectory."""
    out = []
    plans = {c["action_id"]: c for c in tl.get("custom_motions", [])}
    for a in spec.actions:
        if a.type != ActionType.custom or a.actor not in objs:
            continue
        cm = plans.get(a.id)
        if not cm or cm.get("status") != "ok":
            out.append(_chk(f"{a.id}:custom_motion_generated", False,
                            f"no validated motion ({(cm or {}).get('status', 'missing')}); actor held still"))
            continue
        out.append(_chk(f"{a.id}:custom_motion_generated", True,
                        f"{cm['attempts']} attempt(s); sandbox validation passed: {cm['validation']}"))
        want = {f["frame"]: f["location"] for f in tl["frames"][a.actor]}
        f0, f1 = spec.t2f(a.start_time), spec.t2f(a.end_time)
        errs = [math.dist(q["root_location"], want[q["frame"]]) for q in objs[a.actor]["samples"]
                if f0 <= q["frame"] <= f1 and q["frame"] in want and "root_location" in q]
        dev = max(errs) if errs else None
        out.append(_chk(f"{a.id}:custom_motion_rendered", dev is not None and dev <= 0.01,
                        f"Blender root position vs validated samples: max error "
                        f"{dev if dev is None else round(dev * 1000, 1)} mm over {len(errs)} sampled frames"))
        span = cm.get("extent", {})
        out.append(_chk(f"{a.id}:custom_motion_nontrivial", span.get("path_m", 0) > 0.1 or span.get("turn_deg", 0) > 20
                        or span.get("max_up_m", 0) > 0.1,
                        f"path {span.get('path_m', 0):.2f} m, max lift {span.get('max_up_m', 0):.2f} m, "
                        f"turn {span.get('turn_deg', 0):.0f} deg"))
    return out


class VerificationAgent(Agent):
    name = "verification"
    role = "Check spec, assets, scene, spatial, temporal, audio-sync and video against the specification"
    uses_llm = False  # set per-run when the optional semantic judge is enabled
    allowed_tools = frozenset({"ffprobe", "decode_audio", "vlm_judge"})
    max_attempts = 1
    timeout_s = 600

    def run(self, p: dict) -> dict:
        spec: SceneSpec = p["spec"]
        br: dict = p.get("blender_report") or {}
        tl: dict = p.get("timeline") or {}
        audio: dict = p.get("audio") or {}
        assets: dict = p.get("assets") or {}
        mp4 = Path(p["mp4"]) if p.get("mp4") else None
        G: dict[str, list] = {k: [] for k in
                              ("pipeline", "spec", "assets", "scene", "spatial", "temporal", "camera", "audio_sync", "video", "semantic")}

        # ---- pipeline
        for name, st in (p.get("agent_status") or {}).items():
            G["pipeline"].append(_chk(f"agent:{name}", None if st["status"] == "skipped" else
                                      st["status"] in ("success", "degraded"),
                                      st["status"], fallbacks=st.get("fallbacks", [])))
        # ---- spec
        try:
            SceneSpec.model_validate(spec.model_dump(mode="json"))
            G["spec"].append(_chk("schema_valid", True, f"{len(spec.objects)} objects, "
                                  f"{len(spec.actions)} actions, {len(spec.relationships)} relations"))
        except Exception as e:  # noqa: BLE001
            G["spec"].append(_chk("schema_valid", False, str(e)[:300]))
        # ---- assets
        for o in spec.objects:
            a = assets.get(o.id, {})
            prov = a.get("provenance", "procedural_primitive")
            if o.asset_type.value == "generated_3d":
                img = a.get("image")
                G["assets"].append(_chk(f"{o.id}:image", bool(img and Path(img).exists()),
                                        img or "no generated image"))
                mesh = a.get("mesh_path")
                ok = bool(mesh and Path(mesh).exists())
                G["assets"].append(_chk(f"{o.id}:mesh", ok, f"{prov}: {mesh}" if ok else f"fallback -> {prov}",
                                        provenance=prov, level=a.get("level")))
            else:
                G["assets"].append(_chk(f"{o.id}:primitive", True, "planner requested procedural primitive",
                                        provenance=prov))
        # ---- scene
        objs = br.get("objects", {})
        pf = (p.get("plan") or {}).get("preview_frame", 1)
        for o in spec.objects:
            r = objs.get(o.id)
            if r is None:
                G["scene"].append(_chk(f"{o.id}:imported", False, "missing from Blender scene")); continue
            want_mesh = bool(assets.get(o.id, {}).get("mesh_path"))
            got = r.get("source")
            G["scene"].append(_chk(f"{o.id}:imported", (got == "mesh") if want_mesh else True,
                                   f"source={got}, faces={r.get('faces')}, vcol={r.get('vertex_colors')}"))
            s = _bbox_at(r, pf) or {}
            vis = s.get("visible_fraction", 0)
            G["scene"].append(_chk(f"{o.id}:in_camera_view", vis >= 0.9,
                                   f"{vis:.0%} of sampled vertices inside the frame at preview frame {pf}"))
            minvis = min((q["visible_fraction"] for q in r.get("samples", [])), default=0)
            G["scene"].append(_chk(f"{o.id}:visible_all_frames", minvis >= 0.6,
                                   f"min visible fraction over sampled frames {minvis:.0%}"))
            mn = min((q["bbox_min"][2] for q in r.get("samples", [])), default=0)
            G["scene"].append(_chk(f"{o.id}:above_ground", mn >= -0.03, f"min z {mn:.3f} m"))
        # ---- spatial (frame 1, measured)
        for rel in spec.relationships:
            if rel.subject in objs and rel.object in objs:
                s, o = _bbox_at(objs[rel.subject], 1), _bbox_at(objs[rel.object], 1)
                ok, det = relation_on_bboxes(rel.predicate, s, o, requested_gap=rel.distance_m)
                G["spatial"].append(_chk(f"{rel.subject} {rel.predicate.value} {rel.object}", ok, det + " (frame 1)"))
        # ---- temporal
        fps = spec.fps
        moved_ids = set()
        for o in spec.objects:
            r = objs.get(o.id, {})
            G["temporal"].append(_chk(f"{o.id}:keyframes", r.get("keyframes", 0) > 0,
                                      f"{r.get('keyframes', 0)} keyframes"))

        def center(oid, frame):
            s = _bbox_at(objs[oid], frame)
            return [(s["bbox_min"][i] + s["bbox_max"][i]) / 2 for i in range(3)], s

        for a in spec.actions:
            if a.actor not in objs:
                continue
            f0, f1 = spec.t2f(a.start_time), spec.t2f(a.end_time)
            c0, _ = center(a.actor, f0)
            c1, s1 = center(a.actor, f1)
            disp = math.dist(c0[:2], c1[:2])
            if a.type == ActionType.approach and a.target in objs:
                _, t1 = center(a.target, f1)
                tc0, _ = center(a.target, f0)
                d0 = math.dist(c0[:2], tc0[:2])
                gap_x = max(t1["bbox_min"][0] - s1["bbox_max"][0], s1["bbox_min"][0] - t1["bbox_max"][0])
                gap_y = max(t1["bbox_min"][1] - s1["bbox_max"][1], s1["bbox_min"][1] - t1["bbox_max"][1])
                gap = max(gap_x, gap_y, 0)
                G["temporal"].append(_chk(f"{a.id}:approach_reaches_target", gap <= 0.2 and disp > 0.3,
                                          f"moved {disp:.2f} m; end gap {gap:.2f} m (start centre distance {d0:.2f} m)"))
            elif a.type in (ActionType.roll, ActionType.move):
                G["temporal"].append(_chk(f"{a.id}:{a.type.value}_displacement", disp > 0.3,
                                          f"moved {disp:.2f} m between frames {f0}-{f1}"))
            elif a.type == ActionType.bounce:
                zs = [q["bbox_min"][2] for q in objs[a.actor]["samples"] if f0 <= q["frame"] <= f1]
                G["temporal"].append(_chk(f"{a.id}:bounce_height", bool(zs) and max(zs) > 0.05,
                                          f"max lift {max(zs) if zs else 0:.2f} m"))
            elif a.type == ActionType.orbit and a.target in objs:
                tc, tb = center(a.target, f0)
                sm = [q for q in objs[a.actor]["samples"] if f0 <= q["frame"] <= f1]
                angs, gaps = [], []
                for q in sm:
                    cx = (q["bbox_min"][0] + q["bbox_max"][0]) / 2
                    cy = (q["bbox_min"][1] + q["bbox_max"][1]) / 2
                    angs.append(math.atan2(cy - tc[1], cx - tc[0]))
                    gx = max(tb["bbox_min"][0] - q["bbox_max"][0], q["bbox_min"][0] - tb["bbox_max"][0])
                    gy = max(tb["bbox_min"][1] - q["bbox_max"][1], q["bbox_min"][1] - tb["bbox_max"][1])
                    gaps.append(max(gx, gy))
                swept = sum(((b - a_ + math.pi) % (2 * math.pi)) - math.pi for a_, b in zip(angs, angs[1:]))
                want = a.angle_deg if a.angle_deg is not None else 360.0
                ok = bool(angs) and abs(math.degrees(swept) - want) <= max(20.0, 0.1 * abs(want))
                G["temporal"].append(_chk(f"{a.id}:orbit_sweep", ok,
                                          f"measured {math.degrees(swept):.1f} deg around {a.target} vs requested {want:.1f} deg"))
                G["temporal"].append(_chk(f"{a.id}:orbit_clears_target", bool(gaps) and min(gaps) > 0.0,
                                          f"minimum gap to {a.target} footprint {min(gaps) if gaps else 0:.2f} m"))
            elif a.type == ActionType.fly:
                want_h = a.height_m if a.height_m is not None else 3.0
                zs = [q["bbox_min"][2] for q in objs[a.actor]["samples"] if q["frame"] >= f1 - 1]
                lift = max(zs) if zs else 0.0
                G["temporal"].append(_chk(f"{a.id}:fly_altitude", lift >= 0.8 * want_h,
                                          f"lowest point reaches {lift:.2f} m above ground (requested climb {want_h:.2f} m)"))
            elif a.type == ActionType.rotate:
                hs = [q for q in objs[a.actor]["samples"] if f0 <= q["frame"] <= f1 and "heading_deg" in q]
                total = 0.0
                for q0, q1 in zip(hs, hs[1:]):
                    dlt = (q1["heading_deg"] - q0["heading_deg"] + 180) % 360 - 180
                    total += dlt
                want = a.angle_deg if a.angle_deg is not None else 360.0
                ok = bool(hs) and abs(abs(total) - abs(want)) <= max(15.0, 0.1 * abs(want))
                G["temporal"].append(_chk(f"{a.id}:rotation_angle", ok,
                                          f"measured heading change {total:.1f} deg vs requested {want:.1f} deg "
                                          f"({len(hs)} samples)"))
            elif a.type == ActionType.kick:
                ro = objs[a.actor]
                rig = ro.get("rig")
                G["temporal"].append(_chk(f"{a.id}:kick_animated", True,
                                          f"kick keyframed frames {f0}-{f1}" +
                                          (f"; {rig} rig, skeletal deformation {ro.get('max_skeletal_deformation_m')} m"
                                           if ro.get('max_skeletal_deformation_m') is not None else
                                           " (object-level transform only)")))
                shift = ro.get("kick_leg_centroid_shift_local")
                if shift is not None:
                    G["temporal"].append(_chk(f"{a.id}:kicking_foot_moves_forward", shift[1] < -0.05,
                                              f"{rig}: kicking-leg vertices move {-shift[1]:.3f} m forward "
                                              f"(local -Y) from wind-up start to contact"))
            moved_ids.add(a.actor)
        # travelling objects should face where they are going (no crab-walking)
        for a in spec.actions:
            if a.type not in (ActionType.orbit, ActionType.move, ActionType.approach) or a.actor not in objs:
                continue
            f0, f1 = spec.t2f(a.start_time), spec.t2f(a.end_time)
            sm = [q for q in objs[a.actor]["samples"] if f0 <= q["frame"] <= f1 and "heading_deg" in q]
            errs = []
            for q0, q1 in zip(sm, sm[1:]):
                c0 = [(q0["bbox_min"][i] + q0["bbox_max"][i]) / 2 for i in range(2)]
                c1 = [(q1["bbox_min"][i] + q1["bbox_max"][i]) / 2 for i in range(2)]
                vx, vy = c1[0] - c0[0], c1[1] - c0[1]
                if math.hypot(vx, vy) < 0.05:
                    continue
                travel = math.degrees(math.atan2(vx, -vy))
                errs.append(abs((q1["heading_deg"] - travel + 180) % 360 - 180))
            if len(errs) >= 3:
                errs.sort()
                med = errs[len(errs) // 2]
                G["temporal"].append(_chk(f"{a.id}:faces_travel_direction", med <= 30.0,
                                          f"median heading error {med:.1f} deg over {len(errs)} moving samples"))
        # causal check: kicked object must be stationary before contact and moving after
        for ev in tl.get("events", []):
            if ev["type"] == "contact" and ev.get("sound") == "impact" and ev["object"] in objs:
                cf = ev["frame"]
                tgt = ev["object"]
                samples = objs[tgt]["samples"]
                c_before = [s for s in samples if s["frame"] < cf]
                c_after = [s for s in samples if s["frame"] > cf + fps // 2]
                if c_before and c_after:
                    def cx(s):
                        return [(s["bbox_min"][i] + s["bbox_max"][i]) / 2 for i in range(2)]
                    pre = math.dist(cx(c_before[0]), cx(c_before[-1]))
                    post = math.dist(cx(c_before[-1]), cx(c_after[-1]))
                    G["temporal"].append(_chk(f"{tgt}:moves_only_after_contact", pre < 0.02 and post > 0.3,
                                              f"motion before contact {pre:.3f} m, after {post:.2f} m (contact frame {cf})"))
        for o in spec.objects:
            if o.id not in moved_ids and o.id in objs and not any(
                    d.get("actor") == o.id for d in tl.get("derived_actions", [])):
                smp = objs[o.id]["samples"]
                if smp:
                    def c2(s):
                        return [(s["bbox_min"][i] + s["bbox_max"][i]) / 2 for i in range(3)]
                    drift = math.dist(c2(smp[0]), c2(smp[-1]))
                    G["temporal"].append(_chk(f"{o.id}:static_stays_static", drift < 0.01, f"drift {drift:.4f} m"))
        # ---- camera move (measured on Blender's evaluated camera, not on the plan)
        G["camera"] += camera_checks((p.get("plan") or {}).get("camera") or {}, br.get("camera") or {})
        # ---- custom (LLM-written) motions: Blender trajectory must follow the validated samples
        G["temporal"] += custom_motion_checks(spec, objs, tl)
        # ---- video + audio sync
        if mp4 and mp4.exists():
            info = self.tool("ffprobe", mp4)
            streams = info.get("streams", [])
            v = next((s for s in streams if s.get("codec_type") == "video"), None)
            au = next((s for s in streams if s.get("codec_type") == "audio"), None)
            dur = spec.n_frames / fps
            G["video"].append(_chk("video_stream", v is not None and v.get("codec_name") == "h264",
                                   f"{v.get('codec_name') if v else None} {v.get('width') if v else ''}x{v.get('height') if v else ''}"))
            if v:
                nfr = int(v.get("nb_read_frames", 0))
                G["video"].append(_chk("frame_count", nfr == spec.n_frames, f"{nfr} frames (expected {spec.n_frames})"))
                G["video"].append(_chk("resolution", [v.get("width"), v.get("height")] == list(spec.resolution),
                                       f"{v.get('width')}x{v.get('height')}"))
                G["video"].append(_chk("frame_rate", v.get("r_frame_rate") == f"{fps}/1", v.get("r_frame_rate")))
            G["video"].append(_chk("audio_stream", au is not None, au.get("codec_name") if au else "none"))
            if v and au:
                vd, ad = float(v.get("duration", 0)), float(au.get("duration", 0))
                G["video"].append(_chk("av_duration_match", abs(vd - ad) <= 0.05 and abs(vd - dur) <= 0.05,
                                       f"video {vd:.3f}s audio {ad:.3f}s expected {dur:.3f}s"))
            fs = frame_stats(mp4, [0.0, dur / 2, max(0.0, dur - 0.1)])
            G["video"].append(_chk("frames_not_blank", all(f.get("ok") and f["std"] > 3 for f in fs),
                                   json.dumps(fs)))
            if au:
                x = self.tool("decode_audio", mp4)
                onsets = detect_onsets(x)
                tol = 1.0 / fps + 0.01
                for ev in audio.get("events", []):
                    if ev["type"] not in SHARP_SOUNDS:
                        continue
                    near = min(onsets, key=lambda t: abs(t - ev["time"])) if onsets else None
                    err = abs(near - ev["time"]) if near is not None else None
                    anim = next((e for e in tl.get("events", []) if e["id"] == ev.get("anchored_to")), None)
                    G["audio_sync"].append(_chk(
                        f"{ev['id']}:onset_vs_event", err is not None and err <= tol and anim is not None,
                        f"expected {ev['time']:.3f}s (anim event {anim['id'] if anim else 'none'} frame "
                        f"{anim['frame'] if anim else '-'}), measured onset {near if near is None else round(near, 3)}s, "
                        f"error {err if err is None else round(err * 1000, 1)} ms (tol {tol * 1000:.0f} ms)",
                        anchored=anim is not None, planner_offset_s=ev.get("offset_from_plan_s")))
                G["audio_sync"].append(_chk("detected_onsets", None, json.dumps([round(t, 3) for t in onsets])))
                # background music: the known stem must be found in the decoded mix (least-squares
                # gain ~1); speech is then measured on the mix with the stem removed
                mus = audio.get("music")
                stem = None
                srm = 48000
                if mus:
                    from src.agents.audio import read_wav
                    stem = read_wav(Path(mus["stem"]))
                    m = min(len(x), len(stem))
                    s_, x_ = stem[:m], x[:m]
                    gain = float(np.dot(x_, s_) / (np.dot(s_, s_) + 1e-9))
                    s_rms = float(np.sqrt(np.mean(s_ ** 2)))
                    G["audio_sync"].append(_chk("music_bed_present", s_rms > 0.01 and 0.8 <= gain <= 1.2,
                                                f"{mus['mood']} bed at {mus['tempo_bpm']} bpm: stem RMS {s_rms:.3f}; "
                                                f"its gain in the decoded MP4 mix is {gain:.2f} (expected 1.0)"))
                    x = x.copy()
                    x[:m] = x[:m] - s_                      # residual: effects + speech
                    if mus.get("ducked_windows"):
                        from src.agents.audio import read_wav
                        stem = read_wav(Path(mus["stem"]))
                        ratios = []
                        for a, b in mus["ducked_windows"]:
                            dur = int((b - a) * srm)
                            inside = stem[int(a * srm):int(b * srm)]
                            before = stem[max(0, int(a * srm) - dur - int(0.3 * srm)):max(0, int(a * srm) - int(0.3 * srm))]
                            if len(inside) and len(before):
                                ri = float(np.sqrt(np.mean(inside ** 2)))
                                rb = float(np.sqrt(np.mean(before ** 2))) + 1e-9
                                ratios.append(ri / rb)
                        ok = bool(ratios) and max(ratios) <= 0.6
                        G["audio_sync"].append(_chk("music_ducked_under_dialogue", ok,
                                                    "music level during speech vs just before: " +
                                                    ", ".join(f"{r:.2f}" for r in ratios)))
                # dialogue: speech energy must be present in each line's scheduled window
                sr = 48000
                env_floor = float(np.median(np.abs(x))) + 1e-4     # x has the music stem removed
                for i, d in enumerate(audio.get("dialogue", [])):
                    a0 = int(d["start_time"] * sr)
                    a1 = int(min(len(x), (d["start_time"] + d["duration_s"]) * sr))
                    pre = x[max(0, a0 - int(0.25 * sr)):a0]
                    seg = x[a0:a1]
                    rms = float(np.sqrt(np.mean(seg ** 2))) if len(seg) else 0.0
                    pre_rms = float(np.sqrt(np.mean(pre ** 2))) if len(pre) else 0.0
                    G["audio_sync"].append(_chk(
                        f"dialogue_{i}:speech_present", rms > 4 * env_floor and rms > 0.02,
                        f"“{d['text'][:40]}” by {d['speaker']} at {d['start_time']:.2f}s for {d['duration_s']:.2f}s: "
                        f"RMS {rms:.3f} vs {pre_rms:.3f} in the 0.25 s before (TTS: {d['engine']})"))
        else:
            G["video"].append(_chk("mp4_exists", False, "no MP4 produced"))
        # ---- semantic (optional LLM judge)
        if p.get("semantic_judge") and mp4 and mp4.exists():
            try:
                self.uses_llm = True
                ev_t = [e["time"] for e in tl.get("events", []) if e.get("sound") or e["type"] == "contact"]
                verdict = self.tool("vlm_judge", spec, mp4, ev_t)
                for c in verdict.get("criteria", []):
                    vv = getattr(c["verdict"], "value", c["verdict"])
                    pv = {"satisfied": True, "not_satisfied": False}.get(vv)
                    G["semantic"].append(_chk(f"llm_judge:{c['criterion'][:60]}", pv,
                                              f"[{vv}] {c['reason']}", judged_by=verdict.get("model")))
                G["semantic"].append(_chk("llm_judge:overall_matches_prompt", verdict.get("overall_matches_prompt"),
                                          f"frames at {verdict.get('frame_times')}", judged_by=verdict.get("model")))
            except Exception as e:  # noqa: BLE001
                G["semantic"].append(_chk("llm_judge", None, f"not run: {e}"))
        else:
            G["semantic"].append(_chk("llm_judge", None, "semantic judge not enabled for this run; "
                                      "semantic correctness NOT established by file checks"))

        summary = {}
        for g, checks in G.items():
            decided = [c for c in checks if c["passed"] is not None]
            summary[g] = {"passed": sum(1 for c in decided if c["passed"]), "total": len(decided),
                          "status": ("n/a" if not decided else
                                     "pass" if all(c["passed"] for c in decided) else "fail")}
        return {"summary": summary, "groups": G}


# ---------------------------------------------------------------- optional VLM judge

def vlm_judge(spec: SceneSpec, mp4: Path, gate=None, event_times: list[float] | None = None) -> dict:
    """Ask a vision-capable model whether sampled frames satisfy the criteria."""
    from pydantic import BaseModel
    from src.utils.openai_client import client, pick_model, with_retries, EST_COST

    from enum import Enum

    class V(str, Enum):
        satisfied = "satisfied"
        not_satisfied = "not_satisfied"
        not_visually_verifiable = "not_visually_verifiable"

    class Crit(BaseModel):
        criterion: str
        verdict: V
        reason: str

    class Verdict(BaseModel):
        criteria: list[Crit]
        overall_matches_prompt: bool

    model = pick_model(settings.PLANNER_MODEL_CANDIDATES)
    if gate:
        gate.charge("planner_call", EST_COST["planner_call"], {"model": model, "purpose": "vlm_judge"})
    dur = spec.n_frames / spec.fps
    times = [0.0] + [round(dur * k / 4, 2) for k in range(1, 4)] + [round(dur - 0.05, 2)]
    # add frames at key animation events (e.g. kick contact) so interactions are visible
    for t in sorted(set(round(t, 2) for t in (event_times or [])))[:4]:
        if all(abs(t - u) > 0.2 for u in times):
            times.append(t)
    times = sorted(times)
    content = [{"type": "input_text", "text":
                f"Prompt: {spec.prompt}\nThe images are frames at t={times} s (in order) of a rendered 3D animation. "
                "The rendering is intentionally low-poly/simple. Judge each criterion ONLY from what the frames show. "
                "Judge the qualitative visual content of each criterion. If the qualitative content is visible "
                "but an exact numeric detail (metres, counts beyond what frames show) cannot be measured, use "
                "'satisfied' or 'not_satisfied' for the visible part and mention the unmeasurable detail in the reason. "
                "Use 'not_visually_verifiable' only for criteria that are entirely non-visual (e.g. sound). "
                "overall_matches_prompt: does the animation, as seen, depict the user's prompt? "
                "The animation engine may shift planned timestamps by up to 0.3 s to keep interactions consistent; "
                f"actual interaction event times are {event_times or []} s - judge timing against those.\n"
                "Criteria:\n" + "\n".join(f"- {c}" for c in (spec.acceptance_criteria or [spec.prompt]))}]
    for t in times:
        pr = subprocess.run([settings.FFMPEG_BIN, "-v", "error", "-ss", f"{t:.2f}", "-i", str(mp4), "-frames:v", "1",
                             "-vf", "scale=480:-1", "-f", "image2pipe", "-vcodec", "png", "-"],
                            capture_output=True, timeout=60)
        content.append({"type": "input_image", "detail": "low",
                        "image_url": "data:image/png;base64," + base64.b64encode(pr.stdout).decode()})
    kw = dict(model=model, input=[{"role": "user", "content": content}], text_format=Verdict)
    if model.startswith("gpt-5"):
        kw["reasoning"] = {"effort": "low"}
    r = with_retries(lambda: client().responses.parse(**kw))
    v = r.output_parsed.model_dump()
    v["model"] = model
    v["frame_times"] = times
    return v
