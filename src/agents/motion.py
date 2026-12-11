"""Analytic motion model: SceneSpec actions -> per-frame transforms + timed events.

Each supported action is a small parametric motion primitive evaluated in scene
time; the result is sampled at every frame (fixed fps) and later written into
Blender as keyframes. Events that sound must be synchronized with (kick contact,
bounce contacts) are computed here, so audio is anchored to the actual animation
rather than to the planner's guessed timestamps.

This is object-level transform animation. Skeletal deformation (when enabled)
is layered on top separately and reported separately.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from src.schemas.scene import Action, ActionType, SceneSpec, SoundType

# ---------------------------------------------------------------- quaternions


def q_mul(a, b):
    aw, ax, ay, az = a
    bw, bx, by, bz = b
    return (aw * bw - ax * bx - ay * by - az * bz,
            aw * bx + ax * bw + ay * bz - az * by,
            aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw)


def q_axis_angle(axis, ang):
    n = math.sqrt(sum(c * c for c in axis)) or 1.0
    s = math.sin(ang / 2)
    return (math.cos(ang / 2), axis[0] / n * s, axis[1] / n * s, axis[2] / n * s)


def q_rotate(q, v):
    w, x, y, z = q
    p = q_mul(q_mul(q, (0.0, v[0], v[1], v[2])), (w, -x, -y, -z))
    return (p[1], p[2], p[3])


def q_norm(q):
    n = math.sqrt(sum(c * c for c in q)) or 1.0
    return tuple(c / n for c in q)


def ease_in_out(p: float) -> float:
    p = min(max(p, 0.0), 1.0)
    return p * p * (3 - 2 * p)


def ease_out(p: float) -> float:   # decelerating (rolling friction)
    p = min(max(p, 0.0), 1.0)
    return p * (2 - p)


def yaw_facing(dx: float, dy: float) -> float:
    """Yaw (rad) that turns local front (-Y) towards direction (dx, dy)."""
    return math.atan2(dx, -dy)


# ---------------------------------------------------------------- data


@dataclass
class TimedEvent:
    id: str
    type: str            # contact | bounce_contact | action_start | action_end
    sound: str | None    # SoundType value or None
    time: float
    frame: int
    object: str | None
    action_id: str


@dataclass
class Timeline:
    fps: int
    n_frames: int
    frames: dict[str, list[dict]] = field(default_factory=dict)   # id -> per-frame transforms
    events: list[TimedEvent] = field(default_factory=list)
    derived_actions: list[dict] = field(default_factory=list)
    adjustments: list[str] = field(default_factory=list)
    kick_windows: list[dict] = field(default_factory=list)       # for skeletal rig
    custom_motions: list[dict] = field(default_factory=list)     # LLM-written, sandbox-validated


@dataclass
class _ObjState:
    pos: list[float]
    yaw: float
    pitch: float = 0.0
    roll_q: tuple = (1.0, 0.0, 0.0, 0.0)
    z_off: float = 0.0
    bank: float = 0.0               # rotation about the local front axis (custom motions)
    pivot_center: bool = False      # custom motions rotate about the body centre, not the feet


KICK_CONTACT_FRAC = 0.5
DEFAULT_ROLL_TIME = 2.5
MIN_KICK_S = 0.6


def _radius(dims) -> float:
    return max(min(dims[0], dims[1], dims[2]) / 2, 0.05)


def plan_actions(spec: SceneSpec, tl: Timeline) -> list[Action]:
    """Copy of the actions with kick->target-motion consistency enforced."""
    acts = [a.model_copy() for a in spec.actions]
    for k in [a for a in acts if a.type == ActionType.kick]:
        if k.end_time - k.start_time < MIN_KICK_S:
            old = k.end_time
            k.end_time = min(spec.duration_seconds, k.start_time + MIN_KICK_S)
            tl.adjustments.append(f"{k.id}: kick lengthened {old - k.start_time:.2f}s -> "
                                  f"{k.end_time - k.start_time:.2f}s (min readable kick duration)")
    for k in [a for a in acts if a.type == ActionType.kick]:
        contact = k.start_time + KICK_CONTACT_FRAC * (k.end_time - k.start_time)
        follow = [a for a in acts if a.actor == k.target and
                  a.type in (ActionType.roll, ActionType.move, ActionType.bounce)]
        near = [a for a in follow if abs(a.start_time - contact) <= 1.0]
        if near:
            a = near[0]
            if abs(a.start_time - contact) > 1e-6:
                dur = a.end_time - a.start_time
                old = a.start_time
                a.start_time = round(contact, 4)
                a.end_time = min(spec.duration_seconds, a.start_time + dur)
                tl.adjustments.append(
                    f"{a.id}: start re-anchored from {old:.2f}s to kick contact {contact:.2f}s")
        else:
            end = min(spec.duration_seconds, contact + DEFAULT_ROLL_TIME)
            if end - contact > 0.2:
                new = Action(id=f"derived_roll_{k.target}", actor=k.target,
                             type=ActionType.roll, start_time=round(contact, 4),
                             end_time=end, distance_m=None)
                acts.append(new)
                tl.derived_actions.append(new.model_dump(mode="json"))
                tl.adjustments.append(
                    f"added derived roll of '{k.target}' at kick contact {contact:.2f}s "
                    "(kick implies the target moves)")
    return sorted(acts, key=lambda a: a.start_time)


def build_timeline(spec: SceneSpec, layout: dict, dims: dict, custom: dict | None = None) -> Timeline:
    fps = spec.fps
    n = spec.n_frames
    tl = Timeline(fps=fps, n_frames=n)
    custom = custom or {}
    acts = plan_actions(spec, tl)
    for a in acts:
        if a.type == ActionType.custom:
            c = custom.get(a.id) or {"status": "missing"}
            tl.custom_motions.append({k: v for k, v in c.items() if k not in ("samples", "history")}
                                     | {"action_id": a.id, "status": c.get("status", "missing")})
            if c.get("status") != "ok":
                tl.adjustments.append(f"{a.id}: custom motion unavailable ({c.get('status', 'missing')}); actor holds still")

    state = {o.id: _ObjState(pos=list(layout[o.id].position),
                             yaw=math.radians(o.rotation_z_deg)) for o in spec.objects}
    # per-action captured init data
    init: dict[str, dict] = {}
    applied: dict[str, dict] = {a.id: {"p": 0.0} for a in acts}
    last_kicker_dir: dict[str, tuple[float, float]] = {}

    # events (computed analytically, independent of sampling)
    for a in acts:
        if a.type == ActionType.kick:
            ct = a.start_time + KICK_CONTACT_FRAC * (a.end_time - a.start_time)
            tl.events.append(TimedEvent(f"{a.id}_contact", "contact", SoundType.impact.value,
                                        round(ct, 4), spec.t2f(ct), a.target, a.id))
            tl.kick_windows.append({"actor": a.actor, "action_id": a.id,
                                    "start_frame": spec.t2f(a.start_time),
                                    "contact_frame": spec.t2f(ct),
                                    "end_frame": spec.t2f(a.end_time)})
        if a.type == ActionType.bounce:
            cnt = a.count or 2
            for k in range(1, cnt + 1):
                bt = a.start_time + (a.end_time - a.start_time) * k / cnt
                tl.events.append(TimedEvent(f"{a.id}_bounce{k}", "bounce_contact",
                                            SoundType.bounce.value, round(bt, 4),
                                            spec.t2f(bt), a.actor, a.id))
        if a.type == ActionType.roll and a.target and a.distance_m is None:
            # rolls until it touches the target: arrival contact at end_time
            tl.events.append(TimedEvent(f"{a.id}_arrival", "contact", SoundType.thud.value,
                                        a.end_time, spec.t2f(a.end_time), a.target, a.id))
        if a.type == ActionType.custom and (custom.get(a.id) or {}).get("status") == "ok":
            from src.agents.motion_coder import landings
            for k, pl in enumerate(landings(custom[a.id]["samples"]), 1):
                lt = a.start_time + pl * (a.end_time - a.start_time)
                tl.events.append(TimedEvent(f"{a.id}_landing{k}", "landing", SoundType.thud.value,
                                            round(lt, 4), spec.t2f(lt), a.actor, a.id))
        if a.type == ActionType.fly:
            tl.events.append(TimedEvent(f"{a.id}_takeoff", "takeoff", None, a.start_time,
                                        spec.t2f(a.start_time), a.actor, a.id))
        tl.events.append(TimedEvent(f"{a.id}_start", "action_start", None, a.start_time,
                                    spec.t2f(a.start_time), a.actor, a.id))
        tl.events.append(TimedEvent(f"{a.id}_end", "action_end", None, a.end_time,
                                    spec.t2f(a.end_time), a.actor, a.id))
    tl.events.sort(key=lambda e: e.time)

    for oid in state:
        tl.frames[oid] = []

    for f in range(1, n + 1):
        t = (f - 1) / fps
        for a in acts:
            if t + 1e-9 < a.start_time:
                continue
            st = state[a.actor]
            if a.type == ActionType.custom and (custom.get(a.id) or {}).get("status") != "ok":
                continue
            if a.id not in init:
                init[a.id] = _init_action(a, st, state, dims, last_kicker_dir, spec)
                if a.type == ActionType.custom:
                    init[a.id]["samples"] = custom[a.id]["samples"]
            data = init[a.id]
            p = min(1.0, (t - a.start_time) / (a.end_time - a.start_time))
            prev = applied[a.id]["p"]
            if p <= prev and prev > 0.0:
                continue
            _apply(a, data, st, prev, p)
            applied[a.id]["p"] = p
        for oid, st in state.items():
            q = q_axis_angle((0, 0, 1), st.yaw)
            q = q_mul(q, q_axis_angle((1, 0, 0), st.pitch))
            if st.bank:
                q = q_mul(q, q_axis_angle((0, 1, 0), st.bank))
            q = q_norm(q_mul(st.roll_q, q))
            # rolling rotates about the object's centre, but the origin is at
            # bottom-centre: compensate so the centre stays at height h/2
            hc = dims[oid][2] / 2
            rc = q_rotate(q if st.pivot_center else st.roll_q, (0.0, 0.0, hc))
            comp = (-rc[0], -rc[1], hc - rc[2])
            prevq = tl.frames[oid][-1]["quat"] if tl.frames[oid] else None
            if prevq and sum(x * y for x, y in zip(prevq, q)) < 0:
                q = tuple(-c for c in q)
            tl.frames[oid].append({
                "frame": f,
                "location": [round(st.pos[0] + comp[0], 5), round(st.pos[1] + comp[1], 5),
                             round(st.pos[2] + st.z_off + comp[2], 5)],
                "center_xy": [round(st.pos[0], 5), round(st.pos[1], 5)],
                "quat": [round(c, 6) for c in q],
            })
    return tl


def _init_action(a: Action, st: _ObjState, state, dims, last_kicker_dir, spec) -> dict:
    d: dict = {"start": list(st.pos), "yaw0": st.yaw}
    if a.type in (ActionType.approach, ActionType.kick) and a.target:
        tp = state[a.target].pos
        dx, dy = tp[0] - st.pos[0], tp[1] - st.pos[1]
        dist = math.hypot(dx, dy) or 1e-6
        ux, uy = dx / dist, dy / dist
        d["dir"] = (ux, uy)
        d["yaw_target"] = _unwrap(st.yaw, yaw_facing(ux, uy))
        if a.type == ActionType.approach:
            ad, td = dims[a.actor], dims[a.target]
            r_a = abs(ux) * ad[0] / 2 + abs(uy) * ad[1] / 2
            r_t = abs(ux) * td[0] / 2 + abs(uy) * td[1] / 2
            stop = max(0.0, dist - (r_a + r_t + 0.03))
            d["goal"] = [st.pos[0] + ux * stop, st.pos[1] + uy * stop, st.pos[2]]
        else:  # kick
            last_kicker_dir[a.target] = (ux, uy)
    elif a.type == ActionType.move:
        if a.target:
            tp = state[a.target].pos
            dx, dy = tp[0] - st.pos[0], tp[1] - st.pos[1]
        elif a.direction:
            dx, dy = a.direction
        else:
            dx, dy = 1.0, 0.0
        n = math.hypot(dx, dy) or 1.0
        dist = a.distance_m if a.distance_m is not None else (min(n, 2.0) if a.target else 1.5)
        d["goal"] = [st.pos[0] + dx / n * dist, st.pos[1] + dy / n * dist, st.pos[2]]
        d["face_travel"] = True
    elif a.type == ActionType.roll:
        if a.direction:
            dx, dy = a.direction
        elif a.actor in last_kicker_dir:
            dx, dy = last_kicker_dir[a.actor]
        elif a.target:
            tp = state[a.target].pos
            dx, dy = tp[0] - st.pos[0], tp[1] - st.pos[1]
        else:
            dx, dy = 1.0, 0.0
        n = math.hypot(dx, dy) or 1.0
        ux, uy = dx / n, dy / n
        if a.distance_m is not None:
            dist = a.distance_m
        elif a.target:
            tp = state[a.target].pos
            gap = math.hypot(tp[0] - st.pos[0], tp[1] - st.pos[1])
            ad, td = dims[a.actor], dims[a.target]
            dist = max(0.0, gap - (max(ad[0], ad[1]) / 2 + max(td[0], td[1]) / 2 + 0.05))
        else:
            dist = 2.5
        d["dir"] = (ux, uy)
        d["dist"] = dist
        d["radius"] = _radius(dims[a.actor])
    elif a.type == ActionType.orbit:
        tp = state[a.target].pos
        dx, dy = st.pos[0] - tp[0], st.pos[1] - tp[1]
        d["center"] = (tp[0], tp[1])
        d["r"] = math.hypot(dx, dy) or 1.0
        d["theta0"] = math.atan2(dy, dx)
        d["sweep"] = math.radians(a.angle_deg if a.angle_deg is not None else 360.0)
    elif a.type == ActionType.custom:
        if a.target:                              # with a target, "forward" points at it
            tp = state[a.target].pos
            yaw_t = yaw_facing(tp[0] - st.pos[0], tp[1] - st.pos[1])
            st.yaw = _unwrap(st.yaw, yaw_t)
            d["yaw0"] = st.yaw
        d["front"] = (math.sin(st.yaw), -math.cos(st.yaw))
        d["right"] = (-math.cos(st.yaw), -math.sin(st.yaw))
        d["pitch0"] = st.pitch
    elif a.type == ActionType.fly:
        d["h"] = a.height_m if a.height_m is not None else 3.0
        d["dist"] = a.distance_m if a.distance_m is not None else 2.0
        d["front"] = (math.sin(st.yaw), -math.cos(st.yaw))       # local -Y rotated by yaw
    return d


def _face_travel(st: _ObjState, vx: float, vy: float, blend: float = 1.0) -> None:
    """Turn the object so its front (local -Y) points along its velocity."""
    if math.hypot(vx, vy) < 1e-9:
        return
    target = _unwrap(st.yaw, yaw_facing(vx, vy))
    st.yaw = st.yaw + (target - st.yaw) * blend


def _unwrap(cur: float, target: float) -> float:
    while target - cur > math.pi:
        target -= 2 * math.pi
    while target - cur < -math.pi:
        target += 2 * math.pi
    return target


def _apply(a: Action, d: dict, st: _ObjState, p0: float, p1: float) -> None:
    if a.type in (ActionType.move, ActionType.approach):
        e = ease_in_out(p1)
        g, s = d["goal"], d["start"]
        st.pos[0] = s[0] + (g[0] - s[0]) * e
        st.pos[1] = s[1] + (g[1] - s[1]) * e
        if "yaw_target" in d:
            turn = min(1.0, p1 / 0.2)
            st.yaw = d["yaw0"] + (d["yaw_target"] - d["yaw0"]) * ease_in_out(turn)
        elif a.type == ActionType.move and d.get("face_travel"):
            _face_travel(st, g[0] - s[0], g[1] - s[1], blend=min(1.0, p1 / 0.2))
    elif a.type == ActionType.rotate:
        ang = math.radians(a.angle_deg if a.angle_deg is not None else 360.0)
        st.yaw = d["yaw0"] + ang * ease_in_out(p1)
    elif a.type == ActionType.roll:
        e0, e1 = ease_out(p0), ease_out(p1)
        step = (e1 - e0) * d["dist"]
        ux, uy = d["dir"]
        st.pos[0] += ux * step
        st.pos[1] += uy * step
        ang = step / d["radius"]                       # no-slip rolling
        st.roll_q = q_norm(q_mul(q_axis_angle((-uy, ux, 0.0), ang), st.roll_q))
    elif a.type == ActionType.bounce:
        h = a.height_m if a.height_m is not None else 0.6
        cnt = a.count or 2
        x = p1 * cnt
        k = min(int(x), cnt - 1)
        frac = x - k
        st.z_off = 0.0 if p1 >= 1.0 else h * (0.6 ** k) * 4 * frac * (1 - frac)
    elif a.type == ActionType.orbit:
        th = d["theta0"] + d["sweep"] * ease_in_out(p1)
        cx, cy = d["center"]
        st.pos[0] = cx + d["r"] * math.cos(th)
        st.pos[1] = cy + d["r"] * math.sin(th)
        sgn = 1.0 if d["sweep"] >= 0 else -1.0
        # tangent of the circle = direction of travel; ease the turn in over the first 10 %
        _face_travel(st, -math.sin(th) * sgn, math.cos(th) * sgn, blend=min(1.0, 0.25 + p1 / 0.1))
    elif a.type == ActionType.fly:
        e = ease_in_out(p1)
        fx, fy = d["front"]
        st.pos[0] = d["start"][0] + fx * d["dist"] * e
        st.pos[1] = d["start"][1] + fy * d["dist"] * e
        st.pos[2] = d["start"][2] + d["h"] * e
        st.pitch = -math.radians(12) * math.sin(math.pi * p1)   # nose up during the climb, then level
    elif a.type == ActionType.custom:
        S = d["samples"]
        x = min(max(p1, 0.0), 1.0) * (len(S) - 1)
        k = min(int(x), len(S) - 2)
        fr = x - k
        fwd, rgt, up, turn, pitch, roll = [S[k][i] + (S[k + 1][i] - S[k][i]) * fr for i in range(6)]
        fx, fy = d["front"]
        rx, ry = d["right"]
        st.pos[0] = d["start"][0] + fwd * fx + rgt * rx
        st.pos[1] = d["start"][1] + fwd * fy + rgt * ry
        st.pos[2] = d["start"][2] + up
        st.yaw = d["yaw0"] + math.radians(turn)
        st.pitch = d["pitch0"] - math.radians(pitch)       # nose-up positive -> negative X rotation
        st.bank = -math.radians(roll)                       # right-lean positive (local front is -Y)
        st.pivot_center = True
    elif a.type == ActionType.kick:
        if "yaw_target" in d:
            st.yaw = d["yaw0"] + (d["yaw_target"] - d["yaw0"]) * ease_in_out(min(1.0, p1 / 0.3))
        # wind-up (lean back) -> strike (lean forward + lunge) -> recover
        if p1 < 0.35:
            lean = -math.radians(10) * ease_in_out(p1 / 0.35)
            lunge = -0.05 * ease_in_out(p1 / 0.35)
        elif p1 < KICK_CONTACT_FRAC:
            q = (p1 - 0.35) / (KICK_CONTACT_FRAC - 0.35)
            lean = -math.radians(10) + math.radians(25) * ease_in_out(q)
            lunge = -0.05 + 0.17 * ease_in_out(q)
        else:
            q = (p1 - KICK_CONTACT_FRAC) / (1 - KICK_CONTACT_FRAC)
            lean = math.radians(15) * (1 - ease_in_out(q))
            lunge = 0.12 * (1 - ease_in_out(q))
        st.pitch = lean
        ux, uy = d.get("dir", (0.0, -1.0))
        st.pos[0] = d["start"][0] + ux * lunge
        st.pos[1] = d["start"][1] + uy * lunge


def timeline_to_json(tl: Timeline) -> dict:
    return {
        "fps": tl.fps, "n_frames": tl.n_frames,
        "frames": tl.frames,
        "events": [e.__dict__ for e in tl.events],
        "derived_actions": tl.derived_actions,
        "adjustments": tl.adjustments,
        "kick_windows": tl.kick_windows,
        "custom_motions": tl.custom_motions,
    }
