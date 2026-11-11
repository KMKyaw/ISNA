"""Agent 2 - Asset Generation (deterministic prompt templating + OpenAI Image API).

For every object with ``asset_type == generated_3d``:
  1. build a reconstruction-friendly image prompt (isolated object, neutral
     background, full visibility, three-quarter view, simple geometry);
  2. return a cached image if the same (model, quality, size, prompt) was
     generated before - otherwise call the Image API (billable, gated);
  3. obtain an alpha mask (API transparency or local border flood-fill);
  4. produce the TripoSR input: foreground cropped, padded to square with
     foreground ratio 0.85 and composited on 50 % grey (same as TripoSR's
     reference preprocessing in run.py / tsr.utils.resize_foreground).
"""
from __future__ import annotations

import base64
import hashlib
import json
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from config import settings
from src.schemas.scene import AssetType, SceneSpec
from src.utils.agent_base import Agent
from src.utils.openai_client import EST_COST, pick_model, with_retries
from src.utils.safety import SafetyBlocked, is_image_safety_block

INDEX = settings.IMAGES_DIR / "index.json"
VEHICLES = {"car", "truck", "vehicle", "bus", "van", "train", "boat", "plane", "airplane",
            "motorcycle", "bike", "bicycle", "tractor", "spaceship", "flying_car"}


def image_prompt(description: str, category: str) -> str:
    pose = ""
    if category.lower() in VEHICLES:
        pose = " seen from a front three-quarter angle so the front of the vehicle is visible,"
    if category.lower() in ("robot", "person", "character", "humanoid"):
        pose = " standing upright in a neutral pose with both legs and arms clearly visible,"
    return (f"A single {description},{pose} one isolated object centered in the frame, "
            "entire object fully visible with margin around it, three-quarter view from slightly above, "
            "plain uniform light-grey background, soft even studio lighting, no cast shadows, "
            "simple clean shapes, stylized low-poly 3D render, no text, no other objects.")


def cache_key(model: str, quality: str, size: str, prompt: str) -> str:
    return hashlib.sha256(f"{model}|{quality}|{size}|{prompt}".encode()).hexdigest()[:16]


def _load_index() -> dict:
    return json.loads(INDEX.read_text()) if INDEX.exists() else {}


def _save_index(idx: dict) -> None:
    INDEX.parent.mkdir(parents=True, exist_ok=True)
    INDEX.write_text(json.dumps(idx, indent=2))


def openai_image(model: str, prompt: str, size: str, quality: str) -> tuple[bytes, dict]:
    from src.utils.openai_client import client
    base = dict(model=model, prompt=prompt, size=size, quality=quality, n=1,
                moderation="auto")   # OpenAI's stricter image-moderation level
    info = {"transparent_requested": True}
    try:
        r = with_retries(lambda: client().images.generate(**base, background="transparent",
                                                          output_format="png"))
    except Exception as e:  # noqa: BLE001 - model may not support transparency
        from openai import BadRequestError
        if not isinstance(e, BadRequestError) or is_image_safety_block(e):
            raise
        info["transparent_error"] = str(e)[:300]
        info["transparent_requested"] = False
        r = with_retries(lambda: client().images.generate(**base))
    data = base64.b64decode(r.data[0].b64_json)
    u = getattr(r, "usage", None)
    if u is not None:
        info["usage"] = u.model_dump() if hasattr(u, "model_dump") else str(u)
    return data, info


def ensure_alpha(img: Image.Image) -> tuple[Image.Image, str]:
    """Return RGBA with a usable foreground mask and how it was obtained."""
    if img.mode == "RGBA":
        a = np.asarray(img)[..., 3]
        frac_bg = float((a < 16).mean())
        if 0.05 < frac_bg < 0.98:
            return img, "api_transparency"
    rgb = img.convert("RGB")
    w, h = rgb.size
    marker = (255, 0, 255)
    work = rgb.copy()
    for seed in [(0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1), (w // 2, 0), (w // 2, h - 1)]:
        if work.getpixel(seed) != marker:
            ImageDraw.floodfill(work, seed, marker, thresh=28)
    m = np.all(np.asarray(work) == marker, axis=-1)
    alpha = np.where(m, 0, 255).astype(np.uint8)
    out = rgb.convert("RGBA")
    out.putalpha(Image.fromarray(alpha))
    return out, "local_floodfill"


def triposr_input(rgba: Image.Image, ratio: float = 0.85, size: int = 512) -> Image.Image:
    arr = np.asarray(rgba).copy()
    ys, xs = np.where(arr[..., 3] > 0)
    if len(ys) == 0:
        raise ValueError("empty foreground mask")
    fg = arr[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    s = max(fg.shape[:2])
    sq = np.zeros((s, s, 4), np.uint8)
    y0, x0 = (s - fg.shape[0]) // 2, (s - fg.shape[1]) // 2
    sq[y0:y0 + fg.shape[0], x0:x0 + fg.shape[1]] = fg
    n = int(s / ratio)
    full = np.zeros((n, n, 4), np.uint8)
    o = (n - s) // 2
    full[o:o + s, o:o + s] = sq
    f = full.astype(np.float32) / 255.0
    rgb = f[..., :3] * f[..., 3:4] + (1 - f[..., 3:4]) * 0.5
    return Image.fromarray((rgb * 255).astype(np.uint8)).resize((size, size), Image.LANCZOS)


class AssetGenerationAgent(Agent):
    name = "asset_generation"
    role = "Generate isolated 2D reference images for objects that need 3D reconstruction"
    uses_llm = False   # image model is generative, but no LLM reasoning/decisions here
    allowed_tools = frozenset({"openai_image", "billing_charge"})
    max_attempts = 1
    timeout_s = 900

    def run(self, payload: dict) -> dict:
        spec: SceneSpec = payload["spec"]
        allow_api: bool = payload.get("allow_api", False)
        max_new = payload.get("max_new_images", settings.MAX_IMAGES_PER_RUN)
        quality, size = settings.IMAGE_QUALITY, settings.IMAGE_SIZE
        idx = _load_index()
        results = {}
        new_count = 0
        model = None
        for o in spec.objects:
            if o.asset_type != AssetType.generated_3d:
                continue
            prompt = image_prompt(o.description, o.category)
            # cache lookup (any model in our candidate list)
            hit = None
            for m in settings.IMAGE_MODEL_CANDIDATES:
                k = cache_key(m, quality, size, prompt)
                if k in idx and Path(idx[k]["image"]).exists():
                    hit = idx[k]; break
            if hit:
                results[o.id] = {**hit, "cache": "hit"}
                self.logger.log(self.name, "cache_hit", msg=f"{o.id} -> {hit['image']}")
                continue
            if not allow_api:
                self.fallback(f"{o.id}: no cached image and billable API not allowed")
                continue
            if new_count >= max_new:
                self.fallback(f"{o.id}: per-run image cap {max_new} reached")
                continue
            model = model or pick_model(settings.IMAGE_MODEL_CANDIDATES)
            k = cache_key(model, quality, size, prompt)
            est = EST_COST.get(f"image:{model}:{quality}", EST_COST["image:default"])
            try:
                self.tool("billing_charge", f"image:{model}:{quality}", est,
                          {"object": o.id, "prompt_hash": k})
                t0 = time.time()
                data, info = self.tool("openai_image", model, prompt, size, quality)
            except Exception as e:  # noqa: BLE001
                if is_image_safety_block(e):
                    # stop the run: never substitute a primitive for blocked content
                    raise SafetyBlocked("image_generation", [o.id], "openai_image_safety") from e
                self.fallback(f"{o.id}: image generation failed ({type(e).__name__}: {e})")
                continue
            d = settings.IMAGES_DIR / f"{o.id}_{k}"
            d.mkdir(parents=True, exist_ok=True)
            raw = d / "raw.png"
            raw.write_bytes(data)
            img = Image.open(raw)
            rgba, alpha_method = ensure_alpha(img)
            rgba.save(d / "rgba.png")
            prep = triposr_input(rgba)
            prep.save(d / "triposr_input.png")
            a = np.asarray(rgba)[..., 3]
            entry = {"object": o.id, "description": o.description, "prompt": prompt,
                     "model": model, "quality": quality, "size": size, "key": k,
                     "image": str(raw), "rgba": str(d / "rgba.png"),
                     "recon_input": str(d / "triposr_input.png"),
                     "alpha_method": alpha_method,
                     "foreground_fraction": round(float((a > 0).mean()), 4),
                     "api_info": info, "seconds": round(time.time() - t0, 2),
                     "created": time.strftime("%Y-%m-%d %H:%M:%S")}
            (d / "meta.json").write_text(json.dumps(entry, indent=2))
            idx[k] = entry
            _save_index(idx)
            new_count += 1
            results[o.id] = {**entry, "cache": "miss"}
        self.metric("new_images", new_count)
        return results
