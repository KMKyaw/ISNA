"""Kaggle GPU batch job: automatic rigging with UniRig (skeleton + skinning).

Inputs  (private dataset under /kaggle/input/...):
    job_manifest.json   {"job_id", "items": [{"asset_id", "image": "<asset>.ply", "sha256"}]}
    <asset_id>.ply      mesh in Blender world frame (Z up, front -Y), any scale
Outputs (/kaggle/working/outputs/<asset_id>/):
    predict_skeleton.npz  joints, tails, parents, names (+ UniRig-normalised vertices)
    predict_skin.npz      per-vertex skin weights on UniRig's sampled vertices
    skeleton.obj          joint/bone lines for inspection
  report.json             environment, stages, timings, errors

UniRig: github.com/VAST-AI-Research/UniRig (MIT), weights VAST-AI/UniRig on Hugging Face.
Compatibility notes (documented in docs/implementation.md):
  * UniRig targets Python 3.11 / torch 2.3+; Kaggle ships Python 3.13 / torch 2.11, so a
    Python 3.11 venv with torch 2.4.1+cu121 (supports the T4, sm_75) is created with uv.
  * bpy is only needed for file import/export: a stub module satisfies the import, the
    input .npz is built here with UniRig's own RawData class, and results are exported as
    .npz (the armature is built in local Blender).
  * flash-attn 2 does not support the T4: the skeleton transformer uses SDPA, the skin
    point backbone runs with enable_flash=False, and flash_attn.modules.mha.MHA is replaced
    by a torch module with identical parameter names (verified against flash-attn v2.6.3).
  * voxel-skin uses the open3d backend instead of pyrender (no OpenGL needed).
"""
import glob
import json
import os
import subprocess
import sys
import time
import traceback

WORK = "/kaggle/working"
OUT = os.path.join(WORK, "outputs")
os.makedirs(OUT, exist_ok=True)
REPORT = {"started": time.strftime("%Y-%m-%d %H:%M:%S"), "stages": [], "items": [], "errors": []}
T0 = time.time()
VENV = "/tmp/ur"
PY = f"{VENV}/bin/python"
REPO = "/tmp/UniRig"
SHIMS = "/tmp/shims"


def stage(name, **kw):
    rec = {"stage": name, "t": round(time.time() - T0, 1), **kw}
    REPORT["stages"].append(rec)
    print("[stage]", json.dumps(rec)[:500], flush=True)


def save_report():
    REPORT["total_seconds"] = round(time.time() - T0, 1)
    json.dump(REPORT, open(os.path.join(OUT, "report.json"), "w"), indent=2)


def sh(cmd, timeout=1800, env=None, cwd=None):
    p = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout,
                       env={**os.environ, **(env or {})}, cwd=cwd)
    o = p.stdout + "\n" + p.stderr
    print(o[-3000:], flush=True)
    return p.returncode, (o if len(o) < 8000 else o[:3000] + "\n...\n" + o[-5000:])


def must(cmd, name, **kw):
    t = time.time()
    rc, out = sh(cmd, **kw)
    stage(name, rc=rc, seconds=round(time.time() - t, 1))
    if rc != 0:
        REPORT["errors"].append(f"{name}: {out[-2500:]}")
        raise RuntimeError(name)
    return out


MHA_SHIM = r'''
"""Torch re-implementation of flash_attn.modules.mha.MHA (cross-attention path only),
with the same parameter names (Wq, Wkv, out_proj) so pretrained weights load unchanged.
Math follows flash-attn v2.6.3 CrossAttention (non-flash path)."""
import math
import torch
import torch.nn as nn
from einops import rearrange


class MHA(nn.Module):
    def __init__(self, embed_dim, num_heads, num_heads_kv=None, cross_attn=False, qkv_proj_bias=True,
                 out_proj_bias=True, dropout=0.0, softmax_scale=None, causal=False, device=None,
                 dtype=None, **kwargs):
        super().__init__()
        assert cross_attn, "shim implements the cross-attention path used by UniRig"
        kw = {"device": device, "dtype": dtype}
        self.embed_dim, self.num_heads = embed_dim, num_heads
        self.num_heads_kv = num_heads_kv or num_heads
        self.head_dim = embed_dim // num_heads
        self.softmax_scale = softmax_scale
        self.Wq = nn.Linear(embed_dim, embed_dim, bias=qkv_proj_bias, **kw)
        self.Wkv = nn.Linear(embed_dim, 2 * self.head_dim * self.num_heads_kv, bias=qkv_proj_bias, **kw)
        self.out_proj = nn.Linear(embed_dim, embed_dim, bias=out_proj_bias, **kw)

    def forward(self, x, x_kv=None, key_padding_mask=None, **kwargs):
        x_kv = x if x_kv is None else x_kv
        q = rearrange(self.Wq(x), "... (h d) -> ... h d", d=self.head_dim)
        kv = rearrange(self.Wkv(x_kv), "... (two hkv d) -> ... two hkv d", two=2, d=self.head_dim)
        if kv.shape[3] != q.shape[2]:
            kv = kv.repeat_interleave(q.shape[2] // kv.shape[3], dim=3)
        k, v = kv.unbind(dim=2)
        scale = self.softmax_scale or 1.0 / math.sqrt(q.shape[-1])
        scores = torch.einsum("bthd,bshd->bhts", q, k * scale)
        if key_padding_mask is not None:
            scores = scores.masked_fill(~key_padding_mask[:, None, None, :], -10000.0)
        attn = torch.softmax(scores, dim=-1, dtype=v.dtype)
        out = torch.einsum("bhts,bshd->bthd", attn, v)
        return self.out_proj(rearrange(out, "... h d -> ... (h d)"))
'''

PREP = r'''
import json, sys, numpy as np, trimesh
sys.path.insert(0, "/tmp/UniRig")
from src.data.raw_data import RawData
import fast_simplification
src, dst = sys.argv[1], sys.argv[2]
m = trimesh.load(src, force="mesh", process=False)
v = np.asarray(m.vertices, np.float32); f = np.asarray(m.faces, np.int64)
if len(f) > 50000:
    v, f = fast_simplification.simplify(v, f, target_count=50000)
m = trimesh.Trimesh(vertices=v, faces=f)
rd = RawData(vertices=np.asarray(m.vertices, np.float32), vertex_normals=np.asarray(m.vertex_normals, np.float32),
             faces=np.asarray(m.faces, np.int64), face_normals=np.asarray(m.face_normals, np.float32),
             joints=None, tails=None, skin=None, no_skin=None, parents=None, names=None, matrix_local=None)
rd.check(); rd.save(path=dst)
print(json.dumps({"vertices": int(len(m.vertices)), "faces": int(len(m.faces))}))
'''


def patch(path, old, new):
    s = open(path).read()
    if old not in s:
        raise RuntimeError(f"patch target not found in {path}: {old!r}")
    open(path, "w").write(s.replace(old, new))


def main():
    rc, nv = sh("nvidia-smi --query-gpu=name,memory.total --format=csv,noheader")
    REPORT["gpu"] = nv.strip().splitlines()[0] if rc == 0 else None
    REPORT["host_python"] = sys.version.split()[0]
    manifests = glob.glob("/kaggle/input/**/job_manifest.json", recursive=True)
    if not manifests:
        REPORT["errors"].append("job_manifest.json not found"); save_report(); return
    man = json.load(open(manifests[0]))
    REPORT["job_id"] = man.get("job_id")
    in_dir = os.path.dirname(manifests[0])
    stage("manifest", job_id=REPORT["job_id"], n=len(man["items"]))

    # ---- isolated Python 3.11 environment (UniRig's tested setup)
    must(f"{sys.executable} -m pip install -q uv", "pip_uv")
    must(f"uv python install 3.11 && uv venv {VENV} --python 3.11", "uv_python311")
    must(f"uv pip install -p {PY} torch==2.4.1 torchvision==0.19.1 --index-url https://download.pytorch.org/whl/cu121",
         "torch241_cu121")
    must(f"uv pip install -p {PY} numpy==1.26.4 transformers==4.51.3 python-box einops omegaconf "
         f"lightning==2.4.0 pytorch_lightning==2.4.0 addict timm fast-simplification trimesh "
         f"huggingface_hub scipy open3d spconv-cu120 pyyaml tqdm", "deps")
    must(f"uv pip install -p {PY} torch_scatter torch_cluster -f https://data.pyg.org/whl/torch-2.4.0+cu121.html",
         "pyg_scatter_cluster")
    rc, ver = sh(f"{PY} -c \"import torch,sys;print(sys.version.split()[0],torch.__version__,torch.cuda.is_available(),"
                 f"torch.cuda.get_device_capability(0))\"")
    REPORT["venv"] = ver.strip().splitlines()[0] if rc == 0 else ver[-300:]

    # ---- code, shims, config patches
    must(f"git clone -q --depth 1 https://github.com/VAST-AI-Research/UniRig {REPO}", "clone_unirig")
    _, commit = sh(f"git -C {REPO} rev-parse HEAD")
    REPORT["unirig_commit"] = commit.strip().splitlines()[0]
    os.makedirs(f"{SHIMS}/bpy", exist_ok=True)
    open(f"{SHIMS}/bpy/__init__.py", "w").write('"""stub: bpy is only used for file I/O, bypassed in this job"""\n')
    os.makedirs(f"{SHIMS}/flash_attn/modules", exist_ok=True)
    open(f"{SHIMS}/flash_attn/__init__.py", "w").write("")
    open(f"{SHIMS}/flash_attn/modules/__init__.py", "w").write("")
    open(f"{SHIMS}/flash_attn/modules/mha.py", "w").write(MHA_SHIM)
    patch(f"{REPO}/configs/model/unirig_ar_350m_1024_81920_float32.yaml",
          "_attn_implementation: flash_attention_2", "_attn_implementation: sdpa")
    patch(f"{REPO}/configs/model/unirig_skin.yaml",
          "  __target__: ptv3obj\n", "  __target__: ptv3obj\n  enable_flash: False\n")
    patch(f"{REPO}/configs/transform/inference_skin_transform.yaml", "backend: pyrender", "backend: open3d")
    for src, dst, edits in [
        ("quick_inference_skeleton_articulationxl_ar_256.yaml", "k_skeleton.yaml",
         [("export_fbx: skeleton", "export_fbx: ~"), ("precision: bf16-mixed", "precision: 32-true")]),
        ("quick_inference_unirig_skin.yaml", "k_skin.yaml",
         [("export_fbx: result_fbx", "export_fbx: ~"), ("precision: bf16-mixed", "precision: 32-true"),
          ("output_dir: results", "output_dir: ~")]),
    ]:
        s = open(f"{REPO}/configs/task/{src}").read()
        for a, b in edits:
            if a not in s:
                raise RuntimeError(f"task patch missing {a} in {src}")
            s = s.replace(a, b)
        open(f"{REPO}/configs/task/{dst}", "w").write(s)
    stage("patched")

    # ---- inputs -> UniRig raw_data.npz + datalist
    ds = f"{REPO}/dataset_inference_clean"
    os.makedirs(ds, exist_ok=True)
    open(f"{REPO}/prep.py", "w").write(PREP)
    names = []
    for it in man["items"]:
        aid = it["asset_id"]
        out = must(f"{PY} prep.py {os.path.join(in_dir, it['image'])} {ds}/{aid}/raw_data.npz",
                   f"prep_{aid}", cwd=REPO)
        REPORT["items"].append({"asset_id": aid, "prep": out.strip().splitlines()[-1]})
        names.append(aid)
    open(f"{ds}/inference_datalist.txt", "w").write("\n".join(names) + "\n")

    env = {"PYTHONPATH": f"{SHIMS}:{REPO}", "HF_HUB_ENABLE_HF_TRANSFER": "0"}
    must(f"{PY} run.py --task=configs/task/k_skeleton.yaml --seed=12345", "skeleton", env=env, cwd=REPO, timeout=2400)
    must(f"{PY} run.py --task=configs/task/k_skin.yaml --seed=12345", "skin", env=env, cwd=REPO, timeout=2400)

    for rec in REPORT["items"]:
        aid = rec["asset_id"]
        d = os.path.join(OUT, aid)
        os.makedirs(d, exist_ok=True)
        found = {}
        for fn in ("predict_skeleton.npz", "predict_skin.npz", "skeleton.obj"):
            hits = glob.glob(f"{REPO}/**/{aid}/{fn}", recursive=True)
            if hits:
                sh(f"cp '{hits[0]}' '{d}/{fn}'")
                found[fn] = hits[0]
        rec["files"] = found
        rec["ok"] = "predict_skin.npz" in found and "predict_skeleton.npz" in found
    REPORT["success"] = all(r.get("ok") for r in REPORT["items"])
    save_report()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        REPORT["errors"].append(traceback.format_exc()[-2500:])
        REPORT["success"] = False
        save_report()
