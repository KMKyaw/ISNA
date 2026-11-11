"""Deterministic spatial layout from scene-graph relationships.

Borrowed idea (SceneCraft): represent the scene as a graph of explicit spatial
relations and turn it into concrete placements. Our implementation replaces
SceneCraft's LLM-written layout code + iterative visual refinement with a
closed-form, bounding-box based solver, so placements are reproducible and
verifiable.

Conventions: Z up, camera on -Y looking +Y. left=-X, right=+X, front=-Y, behind=+Y.
Each object is described by its normalized bounding box dims (dx, dy, dz) with
origin at bottom-centre.
"""
from __future__ import annotations

import math

from dataclasses import dataclass, field

from src.schemas.scene import ActionType, RelationType, SceneSpec

DEFAULT_GAP = {
    RelationType.left_of: 0.8,
    RelationType.right_of: 0.8,
    RelationType.in_front_of: 0.8,
    RelationType.behind: 0.8,
    RelationType.beside: 0.3,
    RelationType.near: 0.6,
    RelationType.on: 0.0,
}
INVERSE = {
    RelationType.left_of: RelationType.right_of,
    RelationType.right_of: RelationType.left_of,
    RelationType.in_front_of: RelationType.behind,
    RelationType.behind: RelationType.in_front_of,
    RelationType.beside: RelationType.beside,
    RelationType.near: RelationType.near,
}
MIN_APPROACH_SEPARATION = 2.2   # metres between footprints so approach is visible


@dataclass
class Placement:
    id: str
    dims: tuple[float, float, float]
    position: list[float] = field(default_factory=lambda: [0.0, 0.0, 0.0])
    support: str | None = None   # object this one rests "on"
    notes: list[str] = field(default_factory=list)


def place_relative(subj: Placement, pred: RelationType, obj: Placement,
                   gap: float | None) -> None:
    """Place ``subj`` relative to already-placed ``obj`` (bounding boxes)."""
    g = DEFAULT_GAP[pred] if gap is None else gap
    ox, oy, oz = obj.position
    sx, sy, sz = subj.dims
    odx, ody, odz = obj.dims
    if pred == RelationType.left_of:
        subj.position = [ox - (odx / 2 + g + sx / 2), oy, 0.0]
    elif pred == RelationType.right_of:
        subj.position = [ox + (odx / 2 + g + sx / 2), oy, 0.0]
    elif pred == RelationType.in_front_of:
        subj.position = [ox, oy - (ody / 2 + g + sy / 2), 0.0]
    elif pred == RelationType.behind:
        subj.position = [ox, oy + (ody / 2 + g + sy / 2), 0.0]
    elif pred == RelationType.beside:
        subj.position = [ox + (odx / 2 + g + sx / 2), oy, 0.0]
    elif pred == RelationType.near:
        # diagonal offset: right and slightly behind
        d = (max(odx, ody) / 2 + g + max(sx, sy) / 2) * 0.7071
        subj.position = [ox + d, oy + d, 0.0]
    elif pred == RelationType.on:
        subj.position = [ox, oy, oz + odz]
        subj.support = obj.id
    subj.notes.append(f"{pred.value} {obj.id} (gap {g:.2f})")


def check_relation(subj: Placement, pred: RelationType, obj: Placement,
                   tol: float = 0.05) -> tuple[bool, str]:
    """Geometric test of a relation on axis-aligned bounding boxes."""
    sx, sy, sz = subj.position
    ox, oy, oz = obj.position
    sdx, sdy, sdz = subj.dims
    odx, ody, odz = obj.dims
    s_min = (sx - sdx / 2, sy - sdy / 2, sz)
    s_max = (sx + sdx / 2, sy + sdy / 2, sz + sdz)
    o_min = (ox - odx / 2, oy - ody / 2, oz)
    o_max = (ox + odx / 2, oy + ody / 2, oz + odz)
    gap_x = max(o_min[0] - s_max[0], s_min[0] - o_max[0])
    gap_y = max(o_min[1] - s_max[1], s_min[1] - o_max[1])
    planar_gap = max(gap_x, gap_y, 0.0)
    if pred == RelationType.left_of:
        ok = s_max[0] <= o_min[0] + tol
        return ok, f"subject max-x {s_max[0]:.2f} vs object min-x {o_min[0]:.2f}"
    if pred == RelationType.right_of:
        ok = s_min[0] >= o_max[0] - tol
        return ok, f"subject min-x {s_min[0]:.2f} vs object max-x {o_max[0]:.2f}"
    if pred == RelationType.in_front_of:
        ok = s_max[1] <= o_min[1] + tol
        return ok, f"subject max-y {s_max[1]:.2f} vs object min-y {o_min[1]:.2f}"
    if pred == RelationType.behind:
        ok = s_min[1] >= o_max[1] - tol
        return ok, f"subject min-y {s_min[1]:.2f} vs object max-y {o_max[1]:.2f}"
    if pred == RelationType.on:
        overlap_x = s_min[0] < o_max[0] and s_max[0] > o_min[0]
        overlap_y = s_min[1] < o_max[1] and s_max[1] > o_min[1]
        ok = overlap_x and overlap_y and abs(s_min[2] - o_max[2]) <= tol
        return ok, f"subject bottom {s_min[2]:.2f} vs object top {o_max[2]:.2f}"
    if pred == RelationType.beside:
        same_row = abs(sy - oy) <= max(sdy, ody) / 2 + tol
        ok = same_row and planar_gap <= 1.0 + tol and not _overlap(s_min, s_max, o_min, o_max)
        return ok, f"planar gap {planar_gap:.2f} m, |dy|={abs(sy - oy):.2f}"
    if pred == RelationType.near:
        ok = planar_gap <= 1.5 + tol and not _overlap(s_min, s_max, o_min, o_max)
        return ok, f"planar gap {planar_gap:.2f} m"
    return False, "unknown predicate"


def _overlap(amin, amax, bmin, bmax, eps=1e-3) -> bool:
    return all(amin[i] < bmax[i] - eps and amax[i] > bmin[i] + eps for i in range(3))


def solve_layout(spec: SceneSpec, dims: dict[str, tuple[float, float, float]]) -> dict[str, Placement]:
    P = {o.id: Placement(o.id, dims[o.id]) for o in spec.objects}
    placed: set[str] = set()
    rels = list(spec.relationships)

    # root: most-referenced relationship object, else first object
    counts: dict[str, int] = {}
    for r in rels:
        counts[r.object] = counts.get(r.object, 0) + 2
        counts[r.subject] = counts.get(r.subject, 0) + 1
    root = max(counts, key=lambda k: (counts[k], -[o.id for o in spec.objects].index(k))) \
        if counts else spec.objects[0].id
    P[root].position = [0.0, 0.0, 0.0]
    P[root].notes.append("layout root")
    placed.add(root)
    # directional constraints first; side-agnostic ones (beside/near) only place
    # objects that no directional relation has positioned
    side_agnostic = (RelationType.beside, RelationType.near)
    rels.sort(key=lambda r: r.predicate in side_agnostic)

    progress = True
    while progress:
        progress = False
        for r in rels:
            s, o = r.subject, r.object
            if o in placed and s not in placed:
                place_relative(P[s], r.predicate, P[o], r.distance_m)
                placed.add(s)
                progress = True
            elif s in placed and o not in placed:
                if r.predicate == RelationType.on:
                    # object is the support underneath subject
                    P[o].position = [P[s].position[0], P[s].position[1], 0.0]
                    P[s].position[2] = P[o].dims[2]
                    P[s].support = o
                    P[o].notes.append(f"support under {s}")
                else:
                    place_relative(P[o], INVERSE[r.predicate], P[s], r.distance_m)
                placed.add(o)
                progress = True

    # unrelated objects: use planner hint, else a row to the right
    x_cursor = max((p.position[0] + p.dims[0] / 2 for p in P.values() if p.id in placed), default=0.0)
    for o in spec.objects:
        if o.id in placed:
            continue
        if o.position is not None:
            P[o.id].position = [float(o.position[0]), float(o.position[1]), 0.0]
            P[o.id].notes.append("planner position hint (no relationships)")
        else:
            x_cursor += 1.0 + P[o.id].dims[0] / 2
            P[o.id].position = [x_cursor, 0.0, 0.0]
            x_cursor += P[o.id].dims[0] / 2
            P[o.id].notes.append("auto row placement (no relationships)")
        placed.add(o.id)

    _ensure_action_space(spec, P)
    _resolve_collisions(P)
    return P


def _ensure_action_space(spec: SceneSpec, P: dict[str, Placement]) -> None:
    """Approach/kick need visible travel distance: push the actor away from the
    target along their current separation axis (keeps left/right relations)."""
    for a in spec.actions:
        if a.type == ActionType.orbit and a.target:
            s, t = P[a.actor], P[a.target]
            dx, dy = s.position[0] - t.position[0], s.position[1] - t.position[1]
            dist = math.hypot(dx, dy)
            need = math.hypot(t.dims[0], t.dims[1]) / 2 + max(s.dims[0], s.dims[1]) / 2 + 0.6
            if dist < need:
                if dist < 1e-6:
                    dx, dy, dist = 0.0, -1.0, 1.0
                s.position[0] = t.position[0] + dx / dist * need
                s.position[1] = t.position[1] + dy / dist * need
                s.notes.append(f"moved to orbit radius {need:.2f} m around {t.id} (clears its footprint)")
            continue
        if a.type not in (ActionType.approach,) or not a.target:
            continue
        s, t = P[a.actor], P[a.target]
        dx = s.position[0] - t.position[0]
        dy = s.position[1] - t.position[1]
        dist = (dx * dx + dy * dy) ** 0.5
        footprint = max(s.dims[0], s.dims[1]) / 2 + max(t.dims[0], t.dims[1]) / 2
        need = footprint + MIN_APPROACH_SEPARATION
        if dist < need:
            if dist < 1e-6:
                dx, dy, dist = -1.0, 0.0, 1.0
            k = need / dist
            s.position[0] = t.position[0] + dx * k
            s.position[1] = t.position[1] + dy * k
            s.notes.append(f"moved to {need:.2f} m from {t.id} so '{a.type.value}' is visible")


def _resolve_collisions(P: dict[str, Placement]) -> None:
    ids = list(P)
    for _ in range(10):
        moved = False
        for i in range(len(ids)):
            for j in range(i + 1, len(ids)):
                a, b = P[ids[i]], P[ids[j]]
                if a.support == b.id or b.support == a.id:
                    continue
                amin = (a.position[0] - a.dims[0] / 2, a.position[1] - a.dims[1] / 2, a.position[2])
                amax = (a.position[0] + a.dims[0] / 2, a.position[1] + a.dims[1] / 2, a.position[2] + a.dims[2])
                bmin = (b.position[0] - b.dims[0] / 2, b.position[1] - b.dims[1] / 2, b.position[2])
                bmax = (b.position[0] + b.dims[0] / 2, b.position[1] + b.dims[1] / 2, b.position[2] + b.dims[2])
                if _overlap(amin, amax, bmin, bmax):
                    push = (amax[0] - bmin[0]) + 0.1
                    b.position[0] += push
                    b.notes.append(f"collision with {a.id} resolved (+{push:.2f} x)")
                    moved = True
        if not moved:
            break
