"""Kaggle batch-execution client (official Kaggle CLI, subprocess).

Kaggle is used as a batch GPU backend, not a remote shell:
    stage inputs -> private dataset version -> wait until ready ->
    push private GPU kernel (script) -> poll status (timeout) ->
    fetch logs -> download outputs -> verify artifacts.

Credentials are handled entirely by the Kaggle CLI's own auth store; nothing
here reads or prints them.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from config import settings

KAGGLE = shutil.which("kaggle") or "kaggle"


class KaggleError(RuntimeError):
    pass


def _run(args: list[str], timeout: int = 300, check: bool = True) -> str:
    p = subprocess.run([KAGGLE, *args], capture_output=True, text=True, timeout=timeout)
    out = "\n".join(l for l in (p.stdout + p.stderr).splitlines()
                    if "outdated `kaggle` version" not in l)
    if check and p.returncode != 0:
        raise KaggleError(f"kaggle {' '.join(args[:3])} failed ({p.returncode}): {out[-800:]}")
    return out


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


@dataclass
class JobResult:
    job_id: str
    status: str
    submitted: bool
    seconds: float
    output_dir: str | None = None
    report: dict | None = None
    log_path: str | None = None
    errors: list[str] = field(default_factory=list)
    verified_assets: dict = field(default_factory=dict)


class KaggleRunner:
    def __init__(self, username: str = settings.KAGGLE_USERNAME,
                 dataset_slug: str = settings.KAGGLE_DATASET_SLUG,
                 kernel_slug: str = settings.KAGGLE_KERNEL_SLUG,
                 accelerator: str = settings.KAGGLE_ACCELERATOR,
                 kernel_src: Path = settings.KAGGLE_DIR / "reconstruction",
                 code_file: str = "reconstruct.py",
                 staging_name: str = "inputs_staging"):
        self.user = username
        self.dataset = f"{username}/{dataset_slug}"
        self.dataset_slug = dataset_slug
        self.kernel = f"{username}/{kernel_slug}"
        self.kernel_slug = kernel_slug
        self.accelerator = accelerator
        self.kernel_src = kernel_src
        self.code_file = code_file
        self.staging = settings.KAGGLE_DIR / staging_name
        self.push_dir = settings.KAGGLE_DIR / f"push_staging_{kernel_slug}"

    # ------------------------------------------------------------ checks
    def check_access(self) -> dict:
        out = _run(["quota"], timeout=60, check=False)
        info = {"quota_raw": out.strip()}
        m = re.search(r"GPU\s+([\d.]+)h\s+([\d.]+)h\s+([\d.]+)h", out)
        if m:
            info["gpu_used_h"], info["gpu_remaining_h"], info["gpu_total_h"] = map(float, m.groups())
        _run(["kernels", "list", "--mine", "--page-size", "1"], timeout=60)
        info["auth_ok"] = True
        return info

    # ------------------------------------------------------------ inputs
    def stage_inputs(self, items: list[dict], params: dict) -> tuple[str, Path]:
        """items: [{asset_id, path}] -> staging dir with manifest + images."""
        job_id = time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
        if self.staging.exists():
            shutil.rmtree(self.staging)
        self.staging.mkdir(parents=True)
        man = {"job_id": job_id, "params": params, "items": []}
        for it in items:
            dst = self.staging / f"{it['asset_id']}{Path(it['path']).suffix or '.png'}"
            shutil.copy(it["path"], dst)
            man["items"].append({"asset_id": it["asset_id"], "image": dst.name, "sha256": sha256(dst)})
        (self.staging / "job_manifest.json").write_text(json.dumps(man, indent=2))
        (self.staging / "dataset-metadata.json").write_text(json.dumps({
            "title": self.dataset_slug, "id": self.dataset,
            "licenses": [{"name": "CC0-1.0"}]}, indent=2))
        return job_id, self.staging

    def dataset_exists(self) -> bool:
        out = _run(["datasets", "status", self.dataset], timeout=60, check=False)
        return "ready" in out.lower() or "pending" in out.lower()

    def upload_inputs(self, job_id: str) -> str:
        if self.dataset_exists():
            _run(["datasets", "version", "-p", str(self.staging), "-m", f"job {job_id}", "-q"], timeout=600)
            action = "version"
        else:
            # private by default (no --public flag)
            _run(["datasets", "create", "-p", str(self.staging), "-q"], timeout=600)
            action = "create"
        return action

    def wait_dataset_ready(self, timeout_s: int = 600) -> str:
        t0 = time.time()
        while time.time() - t0 < timeout_s:
            out = _run(["datasets", "status", self.dataset], timeout=60, check=False).strip().lower()
            if "ready" in out:
                return "ready"
            if "error" in out:
                raise KaggleError(f"dataset processing error: {out}")
            time.sleep(10)
        raise KaggleError("dataset not ready before timeout")

    # ------------------------------------------------------------ kernel
    def push_kernel(self) -> str:
        if self.push_dir.exists():
            shutil.rmtree(self.push_dir)
        self.push_dir.mkdir(parents=True)
        shutil.copy(self.kernel_src / self.code_file, self.push_dir / self.code_file)
        meta = {
            "id": self.kernel, "title": self.kernel_slug, "code_file": self.code_file,
            "language": "python", "kernel_type": "script", "is_private": True,
            "enable_gpu": True, "enable_tpu": False, "enable_internet": True,
            "dataset_sources": [self.dataset], "competition_sources": [],
            "kernel_sources": [], "model_sources": [],
        }
        (self.push_dir / "kernel-metadata.json").write_text(json.dumps(meta, indent=2))
        shutil.copy(self.push_dir / "kernel-metadata.json", self.kernel_src / "kernel-metadata.json")
        args = ["kernels", "push", "-p", str(self.push_dir), "-t", str(settings.KAGGLE_JOB_TIMEOUT_S)]
        if self.accelerator:
            args += ["--accelerator", self.accelerator]
        return _run(args, timeout=300)

    def status(self) -> str:
        out = _run(["kernels", "status", self.kernel], timeout=60, check=False)
        low = out.lower()
        for key in ("complete", "error", "cancel", "running", "queued"):
            if key in low:
                return {"cancel": "cancelled"}.get(key, key)
        return "unknown:" + out.strip()[-200:]

    def wait(self, timeout_s: int, poll_s: int, on_poll=None) -> str:
        t0 = time.time()
        st = "unknown"
        while time.time() - t0 < timeout_s:
            st = self.status()
            if on_poll:
                on_poll(st, time.time() - t0)
            if st in ("complete", "error", "cancelled"):
                return st
            time.sleep(poll_s)
        return "timeout"

    def logs(self, dest: Path) -> Path:
        out = _run(["kernels", "logs", self.kernel], timeout=120, check=False)
        dest.write_text(out)
        return dest

    def download(self, dest: Path) -> Path:
        dest.mkdir(parents=True, exist_ok=True)
        _run(["kernels", "output", self.kernel, "-p", str(dest), "-o", "-q"], timeout=900)
        return dest

    # ------------------------------------------------------------ verification
    @staticmethod
    def verify_outputs(out_dir: Path, job_id: str, expected: list[str]) -> tuple[dict, list[str]]:
        import trimesh
        errs, verified = [], {}
        rep_path = next(iter(out_dir.rglob("report.json")), None)
        if rep_path is None:
            return {}, ["report.json missing from outputs"]
        rep = json.loads(rep_path.read_text())
        if rep.get("job_id") != job_id:
            errs.append(f"report job_id {rep.get('job_id')} != submitted {job_id} (stale output?)")
        root = rep_path.parent
        items = {i["asset_id"]: i for i in rep.get("items", [])}
        for aid in expected:
            it = items.get(aid)
            if not it or not it.get("ok"):
                errs.append(f"{aid}: reconstruction not ok ({(it or {}).get('error', 'missing')[:200]})")
                continue
            if not it.get("input_sha256_match", False):
                errs.append(f"{aid}: input hash mismatch on Kaggle")
            mp = root / aid / "mesh.obj"
            if not mp.exists():
                errs.append(f"{aid}: mesh.obj missing"); continue
            try:
                m = trimesh.load(mp, force="mesh", process=False)
                ok = len(m.faces) > 100 and len(m.vertices) > 50 and float(m.extents.max()) > 1e-3
                verified[aid] = {"mesh_obj": str(mp), "mesh_ply": str(root / aid / "mesh.ply"),
                                 "mesh_glb": str(root / aid / "mesh.glb"),
                                 "faces": int(len(m.faces)), "vertices": int(len(m.vertices)),
                                 "extents": [round(float(x), 4) for x in m.extents],
                                 "valid": bool(ok), "kaggle_item": it}
                if not ok:
                    errs.append(f"{aid}: degenerate mesh")
            except Exception as e:  # noqa: BLE001
                errs.append(f"{aid}: mesh unreadable: {e}")
        return {"report": rep, "assets": verified}, errs

    # ------------------------------------------------------------ one-shot
    def run_job(self, items: list[dict], dest_root: Path, params: dict | None = None,
                log=print, max_submissions: int = settings.KAGGLE_MAX_SUBMISSIONS,
                verify=None) -> JobResult:
        t0 = time.time()
        params = params or {"mc_resolution": 256, "chunk_size": 8192, "render_views": True}
        job_id, _ = self.stage_inputs(items, params)
        res = JobResult(job_id=job_id, status="staged", submitted=False, seconds=0.0)
        log(f"staged job {job_id} with {len(items)} images")
        action = self.upload_inputs(job_id)
        log(f"dataset {action}: {self.dataset}")
        self.wait_dataset_ready()
        log("dataset ready")
        expected = [i["asset_id"] for i in items]
        for sub in range(1, max_submissions + 1):
            out = self.push_kernel()
            res.submitted = True
            log(f"kernel pushed (submission {sub}): {out.strip()[-200:]}")
            time.sleep(15)
            st = self.wait(settings.KAGGLE_JOB_TIMEOUT_S, settings.KAGGLE_POLL_S,
                           on_poll=lambda s, e: log(f"status={s} elapsed={e:.0f}s"))
            res.status = st
            job_dir = dest_root / job_id
            dest_root.mkdir(parents=True, exist_ok=True)
            res.log_path = str(self.logs(dest_root / f"{job_id}_sub{sub}.log"))
            if st == "complete":
                self.download(job_dir)
                res.output_dir = str(job_dir)
                verified, errs = (verify or self.verify_outputs)(job_dir, job_id, expected)
                res.report = verified.get("report")
                res.verified_assets = verified.get("assets", {})
                res.errors += errs
                if res.verified_assets:
                    break
            else:
                res.errors.append(f"submission {sub}: kernel status {st}")
                if st == "timeout":
                    break
        res.seconds = round(time.time() - t0, 1)
        return res
