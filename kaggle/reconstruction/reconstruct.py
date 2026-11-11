"""Kaggle GPU batch job: single-image 3D reconstruction with TripoSR.

Inputs  (private dataset mounted under /kaggle/input/...):
    job_manifest.json   {"job_id": ..., "items": [{"asset_id", "image", "sha256"}], "params": {...}}
    <asset_id>.png      preprocessed RGB input (object on 50% grey, fg ratio 0.85)
Outputs (/kaggle/working/outputs/):
    <asset_id>/mesh.obj, mesh.glb, mesh.ply   (vertex colours)
    <asset_id>/views/*.png                    (TripoSR NeRF renders, evidence)
    report.json                               execution report (env, timings, GPU memory, errors)

Model: stabilityai/TripoSR (MIT), code: github.com/VAST-AI-Research/TripoSR.
Compatibility shims (documented in docs/implementation.md):
  * torchmcubes (needs CUDA compilation) -> scikit-image marching cubes with
    identical vertex ordering; face orientation fixed by signed volume.
  * rembg (only used for background removal, which we do locally) -> stub.
"""
import glob
import json
import os
import socket
import subprocess
import sys
import time
import traceback

WORK = "/kaggle/working"
OUT = os.path.join(WORK, "outputs")
os.makedirs(OUT, exist_ok=True)
REPORT = {"started": time.strftime("%Y-%m-%d %H:%M:%S"), "stages": [], "items": [], "errors": []}
T0 = time.time()


def stage(name, **kw):
    rec = {"stage": name, "t": round(time.time() - T0, 2), **kw}
    REPORT["stages"].append(rec)
    print("[stage]", json.dumps(rec), flush=True)


def save_report():
    REPORT["total_seconds"] = round(time.time() - T0, 2)
    with open(os.path.join(OUT, "report.json"), "w") as f:
        json.dump(REPORT, f, indent=2)


def sh(cmd, timeout=900):
    p = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout)
    o = p.stdout + "\n" + p.stderr
    return p.returncode, (o if len(o) < 8000 else o[:4000] + "\n...\n" + o[-4000:])


WORKER = r'''
import json, os, sys, time, types, hashlib
import numpy as np
import torch
from PIL import Image

# ---- shims -------------------------------------------------------------
rembg_stub = types.ModuleType("rembg")
rembg_stub.new_session = lambda *a, **k: None
rembg_stub.remove = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("rembg stubbed"))
sys.modules["rembg"] = rembg_stub
mc = types.ModuleType("torchmcubes")
def marching_cubes(vol, thresh):
    from skimage import measure
    v = vol.detach().float().cpu().numpy()
    verts, faces, _, _ = measure.marching_cubes(v, float(thresh))
    verts = np.ascontiguousarray(verts[:, ::-1])          # (x,y,z) like torchmcubes
    return torch.from_numpy(verts.copy()).float(), torch.from_numpy(faces.astype(np.int64))
mc.marching_cubes = marching_cubes
sys.modules["torchmcubes"] = mc
sys.path.insert(0, sys.argv[1])
from tsr.system import TSR
import trimesh

manifest = json.load(open(sys.argv[2])); in_dir = os.path.dirname(sys.argv[2]); out = sys.argv[3]
params = manifest.get("params", {})
res = int(params.get("mc_resolution", 256))
dev = "cuda:0" if torch.cuda.is_available() else "cpu"
t = time.time()
def load_tsr():
    """TSR.from_pretrained with a verified key-remapping step.

    Newer transformers releases rename ViT (DINO) parameters, so the TripoSR
    checkpoint no longer loads strictly. We remap only when the mapping is
    provably structure-preserving: same number of unmatched tensors on both
    sides and identical shapes pairwise (in registration order); fused qkv
    projections are handled by concatenating query/key/value.
    """
    import re
    from huggingface_hub import hf_hub_download
    from omegaconf import OmegaConf
    cfg = OmegaConf.load(hf_hub_download("stabilityai/TripoSR", "config.yaml")); OmegaConf.resolve(cfg)
    model = TSR(cfg)
    ckpt = torch.load(hf_hub_download("stabilityai/TripoSR", "model.ckpt"), map_location="cpu")
    msd = model.state_dict()
    info = {"ckpt_tensors": len(ckpt), "model_tensors": len(msd)}
    miss = [k for k in msd if k not in ckpt]
    unexp = [k for k in ckpt if k not in msd]
    info["unmatched_model"] = miss[:12]; info["unmatched_ckpt"] = unexp[:12]
    info["n_unmatched_model"] = len(miss); info["n_unmatched_ckpt"] = len(unexp)
    def translate(k):
        # transformers>=5 ViT naming (verified against transformers 5.20.2 modeling_vit.py)
        if not k.startswith("image_tokenizer.model."):
            return k
        k = re.sub(r"\.encoder\.layer\.(\d+)\.", r".layers.\1.", k)
        for old_, new_ in ((".attention.attention.query.", ".attention.q_proj."),
                           (".attention.attention.key.", ".attention.k_proj."),
                           (".attention.attention.value.", ".attention.v_proj."),
                           (".attention.output.dense.", ".attention.o_proj."),
                           (".intermediate.dense.", ".mlp.fc1."),
                           (".output.dense.", ".mlp.fc2.")):
            k = k.replace(old_, new_)
        return k
    new = {}
    if miss or unexp:
        for k, v in ckpt.items():
            t = translate(k) if k not in msd else k
            new[t] = v
        info["remapped"] = sum(1 for k in ckpt if k not in msd)
        info["remap_examples"] = [f"{k} -> {translate(k)}" for k in unexp[:4]]
        left_m = [k for k in msd if k not in new]
        left_c = [k for k in new if k not in msd]
        if left_m or left_c:
            raise RuntimeError(f"unresolved keys after rename: model {left_m[:8]} ckpt {left_c[:8]}; {info}")
        bad = [k for k in msd if new[k].shape != msd[k].shape]
        if bad:
            raise RuntimeError(f"shape mismatch after rename: {bad[:5]}")
    else:
        new = ckpt
    model.load_state_dict(new, strict=True)
    info["strict_load_ok"] = True
    return model, info

model, load_info = load_tsr()
model.renderer.set_chunk_size(int(params.get("chunk_size", 8192)))
model.to(dev)
load_s = time.time() - t
items = []
for it in manifest["items"]:
    rec = {"asset_id": it["asset_id"], "ok": False}
    try:
        p = os.path.join(in_dir, it["image"])
        rec["input_sha256"] = hashlib.sha256(open(p, "rb").read()).hexdigest()
        rec["input_sha256_match"] = rec["input_sha256"] == it.get("sha256")
        img = Image.open(p).convert("RGB")
        if torch.cuda.is_available():
            torch.cuda.reset_peak_memory_stats(); torch.cuda.synchronize()
        t = time.time()
        with torch.no_grad():
            codes = model([img], device=dev)
        if torch.cuda.is_available(): torch.cuda.synchronize()
        rec["inference_s"] = round(time.time() - t, 3)
        t = time.time()
        mesh = model.extract_mesh(codes, True, resolution=res)[0]
        rec["extract_s"] = round(time.time() - t, 3)
        rec["raw_faces"] = int(len(mesh.faces))
        # keep significant connected components (remove floaters)
        parts = mesh.split(only_watertight=False)
        if len(parts) > 1:
            big = max(len(q.faces) for q in parts)
            keep = [q for q in parts if len(q.faces) >= 0.05 * big]
            rec["components_total"] = len(parts); rec["components_kept"] = len(keep)
            mesh = trimesh.util.concatenate(keep)
        try:
            vol = float(mesh.volume)
            if vol < 0:
                mesh.invert(); rec["faces_inverted"] = True
            rec["volume"] = abs(vol)
        except Exception as e:
            rec["volume_error"] = str(e)
        d = os.path.join(out, it["asset_id"]); os.makedirs(d, exist_ok=True)
        for ext in ("obj", "glb", "ply"):
            mesh.export(os.path.join(d, f"mesh.{ext}"))
        rec.update(faces=int(len(mesh.faces)), vertices=int(len(mesh.vertices)),
                   watertight=bool(mesh.is_watertight),
                   extents=[float(x) for x in mesh.extents],
                   bounds=[[float(x) for x in b] for b in mesh.bounds],
                   has_vertex_colors=mesh.visual.kind == "vertex")
        if params.get("render_views", True):
            vd = os.path.join(d, "views"); os.makedirs(vd, exist_ok=True)
            views = model.render(codes, n_views=4, return_type="pil")[0]
            for i, v in enumerate(views): v.save(os.path.join(vd, f"view_{i}.png"))
        if torch.cuda.is_available():
            rec["peak_gpu_mem_mb"] = round(torch.cuda.max_memory_allocated() / 2**20, 1)
        rec["ok"] = True
    except Exception as e:
        import traceback; rec["error"] = traceback.format_exc()[-2000:]
    items.append(rec); print("[item]", json.dumps(rec)[:600], flush=True)
json.dump({"model_load_s": round(load_s, 2), "device": dev, "items": items, "load_info": load_info},
          open(os.path.join(out, "worker_result.json"), "w"), indent=2)
'''


def main():
    # ---- environment
    import platform
    REPORT["python"] = sys.version.split()[0]
    REPORT["platform"] = platform.platform()
    rc, nv = sh("nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader")
    REPORT["gpu"] = nv.strip() if rc == 0 else None
    try:
        socket.create_connection(("huggingface.co", 443), timeout=8).close()
        REPORT["internet"] = True
    except OSError:
        REPORT["internet"] = False
    try:
        import torch
        REPORT["torch"] = torch.__version__
        REPORT["cuda_available"] = torch.cuda.is_available()
        if torch.cuda.is_available():
            REPORT["cuda_capability"] = list(torch.cuda.get_device_capability(0))
            REPORT["torch_arch_list"] = torch.cuda.get_arch_list()
    except Exception as e:  # noqa
        REPORT["errors"].append(f"torch import: {e}")
    stage("env", gpu=REPORT.get("gpu"), internet=REPORT["internet"])

    manifests = glob.glob("/kaggle/input/**/job_manifest.json", recursive=True)
    if not manifests:
        REPORT["errors"].append("job_manifest.json not found under /kaggle/input")
        save_report(); return
    REPORT["manifest_path"] = manifests[0]
    manifest = json.load(open(manifests[0]))
    REPORT["job_id"] = manifest.get("job_id")
    stage("manifest", job_id=REPORT["job_id"], n_items=len(manifest["items"]))
    if not REPORT["internet"]:
        REPORT["errors"].append("no internet: cannot fetch TripoSR code/weights")
        save_report(); return

    # ---- dependencies (only what is missing on the Kaggle image)
    rc, outp = sh(f"{sys.executable} -m pip install -q omegaconf==2.3.0 einops trimesh scikit-image", 900)
    stage("pip", rc=rc)
    if rc != 0:
        REPORT["errors"].append("pip: " + outp[-800:])
    repo = "/tmp/TripoSR"  # outside /kaggle/working so it is not part of the outputs
    if not os.path.isdir(repo):
        rc, outp = sh(f"git clone --depth 1 https://github.com/VAST-AI-Research/TripoSR {repo}")
        if rc != 0:
            REPORT["errors"].append("git clone: " + outp[-800:]); save_report(); return
    rc, commit = sh(f"git -C {repo} rev-parse HEAD")
    REPORT["triposr_commit"] = commit.strip()
    try:
        import transformers
        REPORT["transformers"] = transformers.__version__
    except Exception:
        pass
    stage("code", commit=REPORT["triposr_commit"])

    wpath = "/tmp/tsr_worker.py"
    open(wpath, "w").write(WORKER)
    attempts = [None]
    for i, pin in enumerate(attempts):
        if pin:
            rc, outp = sh(f"{sys.executable} -m pip install -q {pin}", 900)
            stage("pip_fallback", pin=pin, rc=rc)
            REPORT["transformers_fallback"] = pin
        t = time.time()
        rc, outp = sh(f"{sys.executable} {wpath} {repo} {manifests[0]} {OUT}", 3000)
        stage("worker", attempt=i + 1, rc=rc, seconds=round(time.time() - t, 1))
        print(outp, flush=True)
        wr = os.path.join(OUT, "worker_result.json")
        if rc == 0 and os.path.exists(wr):
            res = json.load(open(wr))
            REPORT["items"] = res["items"]
            REPORT["model_load_s"] = res["model_load_s"]
            REPORT["device"] = res["device"]
            REPORT["load_info"] = res.get("load_info")
            if any(x.get("ok") for x in res["items"]):
                break
        REPORT["errors"].append(f"worker attempt {i + 1} rc={rc}: {outp[:2500]} ... {outp[-2500:]}")
    REPORT["success"] = any(x.get("ok") for x in REPORT["items"])
    save_report()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        REPORT["errors"].append(traceback.format_exc()[-2000:])
        save_report()
        raise
