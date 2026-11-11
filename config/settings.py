"""Central configuration. Secrets come only from environment / .env (never committed)."""
from __future__ import annotations

import os
import shutil
from pathlib import Path

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover
    load_dotenv = None

ROOT = Path(__file__).resolve().parents[1]
if load_dotenv:
    load_dotenv(ROOT / ".env")

ASSETS = ROOT / "assets"
IMAGES_DIR = ASSETS / "images"
MESHES_DIR = ASSETS / "meshes"
AUDIO_DIR = ASSETS / "audio"
PRIMITIVE_LIBRARY = ASSETS / "library"
OUTPUTS = ROOT / "outputs"
KAGGLE_DIR = ROOT / "kaggle"

# ---- OpenAI -------------------------------------------------------------
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
# Preferred models, in order; the first one available to the key is used.
PLANNER_MODEL_CANDIDATES = [m for m in os.getenv(
    "PLANNER_MODELS", "gpt-5-mini,gpt-5,gpt-4.1-mini,gpt-4o-mini").split(",") if m]
IMAGE_MODEL_CANDIDATES = [m for m in os.getenv(
    "IMAGE_MODELS", "gpt-image-1-mini,gpt-image-1,gpt-image-1.5").split(",") if m]
IMAGE_SIZE = os.getenv("IMAGE_SIZE", "1024x1024")
IMAGE_QUALITY = os.getenv("IMAGE_QUALITY", "medium")
# Billable calls require explicit opt-in on every run (CLI flag or env).
ALLOW_BILLABLE = os.getenv("ALLOW_BILLABLE", "0") == "1"
MAX_IMAGES_PER_RUN = int(os.getenv("MAX_IMAGES_PER_RUN", "3"))
MAX_PLANNER_ATTEMPTS = int(os.getenv("MAX_PLANNER_ATTEMPTS", "3"))

# ---- Kaggle -------------------------------------------------------------
KAGGLE_USERNAME = os.getenv("KAGGLE_USERNAME", "kaungmyatkyaw")
KAGGLE_DATASET_SLUG = os.getenv("KAGGLE_DATASET_SLUG", "agentic3d-recon-inputs")
KAGGLE_KERNEL_SLUG = os.getenv("KAGGLE_KERNEL_SLUG", "agentic3d-triposr-recon")
KAGGLE_ACCELERATOR = os.getenv("KAGGLE_ACCELERATOR", "NvidiaTeslaT4")
KAGGLE_JOB_TIMEOUT_S = int(os.getenv("KAGGLE_JOB_TIMEOUT_S", "3600"))
KAGGLE_POLL_S = int(os.getenv("KAGGLE_POLL_S", "30"))
KAGGLE_MAX_SUBMISSIONS = int(os.getenv("KAGGLE_MAX_SUBMISSIONS", "2"))


def _find_blender() -> str | None:
    env = os.getenv("BLENDER_BIN")
    if env and Path(env).exists():
        return env
    for c in ("/Applications/Blender.app/Contents/MacOS/Blender",
              shutil.which("blender") or ""):
        if c and Path(c).exists():
            return c
    return None


BLENDER_BIN = _find_blender()
FFMPEG_BIN = shutil.which("ffmpeg")
FFPROBE_BIN = shutil.which("ffprobe")
BLENDER_TIMEOUT_S = int(os.getenv("BLENDER_TIMEOUT_S", "900"))
RENDER_ENGINE = os.getenv("RENDER_ENGINE", "EEVEE")  # EEVEE | WORKBENCH | CYCLES
RENDER_SAMPLES = int(os.getenv("RENDER_SAMPLES", "16"))
