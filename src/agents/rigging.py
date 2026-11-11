"""Learned rigging with UniRig on Kaggle (proposal scope (d): rigged objects using an
existing model). Local side: export the oriented mesh, submit the batch job, validate
and cache the predicted skeleton + skin weights, and map them back to the mesh frame.

UniRig works in its own normalised frame ([-1, 1] on the largest bounding-box extent);
`to_mesh_frame` recovers the affine map by matching the bounding boxes of the vertices we
sent and the vertices UniRig returns.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import numpy as np

from config import settings
from src.cloud.kaggle_runner import KaggleRunner, sha256

RIG_DIR = settings.ASSETS / "rigs"
RIG_INDEX = RIG_DIR / "index.json"


def _load_index() -> dict:
    return json.loads(RIG_INDEX.read_text()) if RIG_INDEX.exists() else {}


def export_oriented_mesh(mesh_path: str, orient_matrix, out_path: Path) -> Path:
    """Mesh in the pipeline's frame (Z up, front -Y), as Blender would see it."""
    import trimesh
    m = trimesh.load(mesh_path, force="mesh", process=False)
    R = np.asarray(orient_matrix, float)
    v = np.asarray(m.vertices) @ R.T
    out = trimesh.Trimesh(vertices=v, faces=np.asarray(m.faces), process=False)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out.export(out_path)
    return out_path


def load_npz(path: Path) -> dict:
    d = np.load(path, allow_pickle=True)
    return {k: d[k][()] if d[k].dtype == object and d[k].shape == () else d[k] for k in d.files}


def verify_rig_outputs(out_dir: Path, job_id: str, expected: list[str]) -> tuple[dict, list[str]]:
    errs, assets = [], {}
    rep_path = next(iter(Path(out_dir).rglob("report.json")), None)
    if rep_path is None:
        return {}, ["report.json missing"]
    rep = json.loads(rep_path.read_text())
    if rep.get("job_id") != job_id:
        errs.append(f"report job_id {rep.get('job_id')} != {job_id}")
    for aid in expected:
        d = rep_path.parent / aid
        try:
            sk = load_npz(d / "predict_skeleton.npz")
            skin = load_npz(d / "predict_skin.npz")
            joints = np.asarray(sk["joints"], float)
            parents = list(sk["parents"])
            w = np.asarray(skin["skin"], float)
            ok = (len(joints) >= 4 and w.ndim == 2 and w.shape[1] == len(joints)
                  and parents[0] is None and all(p is None or 0 <= int(p) < i for i, p in enumerate(parents)))
            row_sum = w.sum(1)
            assets[aid] = {"dir": str(d), "joints": int(len(joints)), "skin_shape": list(w.shape),
                           "weights_sum_mean": round(float(row_sum.mean()), 4),
                           "names": [str(n) for n in sk.get("names", [])][:60], "valid": bool(ok)}
            if not ok:
                errs.append(f"{aid}: invalid skeleton/skin arrays")
        except Exception as e:  # noqa: BLE001
            errs.append(f"{aid}: unreadable outputs: {e}")
    return {"report": rep, "assets": assets}, errs


def run_rig_job(items: list[dict], log=print):
    """items: [{asset_id, mesh_path, orient_matrix}] -> verified rig outputs (cached by input hash)."""
    RIG_DIR.mkdir(parents=True, exist_ok=True)
    staged = []
    for it in items:
        p = export_oriented_mesh(it["mesh_path"], it["orient_matrix"], RIG_DIR / "inputs" / f"{it['asset_id']}.ply")
        staged.append({"asset_id": it["asset_id"], "path": str(p), "sha": sha256(p),
                       "mesh_path": it["mesh_path"]})
    kr = KaggleRunner(dataset_slug="agentic3d-rig-inputs", kernel_slug="agentic3d-unirig-rig",
                      kernel_src=settings.KAGGLE_DIR / "rigging", code_file="rig.py",
                      staging_name="rig_inputs_staging")
    log(kr.check_access())
    t0 = time.time()
    res = kr.run_job([{"asset_id": s["asset_id"], "path": s["path"]} for s in staged], RIG_DIR / "jobs",
                     params={}, log=log, verify=verify_rig_outputs)
    rd = res.__dict__
    (RIG_DIR / "jobs" / f"{res.job_id}_result.json").write_text(json.dumps(rd, indent=2, default=str))
    idx = _load_index()
    for s in staged:
        a = res.verified_assets.get(s["asset_id"])
        if a and a["valid"]:
            idx[s["sha"]] = {**a, "asset_id": s["asset_id"], "input_ply": s["path"], "job_id": res.job_id,
                             "mesh_path": s["mesh_path"],
                             "model": "UniRig (VAST-AI/UniRig, articulation-xl)", "seconds": round(time.time() - t0, 1)}
    RIG_INDEX.write_text(json.dumps(idx, indent=2))
    return res


def to_mesh_frame(sent_vertices: np.ndarray, unirig_vertices: np.ndarray):
    """Affine (scale s, offset c) with mesh = unirig * s + c, from matching bounding boxes."""
    smin, smax = sent_vertices.min(0), sent_vertices.max(0)
    umin, umax = unirig_vertices.min(0), unirig_vertices.max(0)
    s = float(np.max(smax - smin) / max(np.max(umax - umin), 1e-9))
    c = (smin + smax) / 2 - s * (umin + umax) / 2
    return s, c


def find_rig(mesh_path: str) -> dict | None:
    """Cached, validated UniRig result for a reconstructed mesh, if any."""
    for e in _load_index().values():
        if e.get("mesh_path") == mesh_path and e.get("valid"):
            return e
    return None


def prepare_rig_for_blender(entry: dict, out_path: Path, top_k: int = 4) -> Path:
    """Skeleton + sparse skin weights expressed in the oriented mesh frame (the frame of
    the PLY sent to Kaggle, i.e. before the Blender-side scale / bottom-centre offset)."""
    import trimesh
    sent = np.asarray(trimesh.load(entry["input_ply"], force="mesh", process=False).vertices, float)
    d = Path(entry["dir"])
    sk = load_npz(d / "predict_skeleton.npz")
    skin = load_npz(d / "predict_skin.npz")
    s, c = to_mesh_frame(sent, np.asarray(sk["vertices"], float))
    joints = np.asarray(sk["joints"], float) * s + c
    tails = np.asarray(sk["tails"], float) * s + c if sk.get("tails") is not None else None
    if tails is None:
        tails = joints.copy()
        for i, p in enumerate(sk["parents"]):
            if p is not None:
                tails[int(p)] = joints[i]
    pts = np.asarray(skin["vertices"], float) * s + c
    w = np.asarray(skin["skin"], float)
    k = min(top_k, w.shape[1])
    idx = np.argsort(-w, axis=1)[:, :k]
    val = np.take_along_axis(w, idx, axis=1)
    val = val / np.maximum(val.sum(1, keepdims=True), 1e-9)
    parents = np.array([-1 if p is None else int(p) for p in sk["parents"]], np.int64)
    names = np.array([str(n) for n in sk["names"]]) if sk.get("names") is not None else \
        np.array([f"bone_{i}" for i in range(len(joints))])
    out_path.parent.mkdir(parents=True, exist_ok=True)
    np.savez(out_path, joints=joints.astype(np.float32), tails=tails.astype(np.float32), parents=parents,
             names=names, points=pts.astype(np.float32), w_idx=idx.astype(np.int32), w_val=val.astype(np.float32),
             frame_scale=np.float32(s))
    return out_path
