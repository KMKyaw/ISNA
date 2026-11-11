"""Agent 6 - Audio (deterministic tool agent, no LLM).

* Anchors every planned sound to the animation event it belongs to
  (linked action > same sound type nearest in time > planner time).
* Synthesizes sound effects procedurally with numpy (no licence issues:
  generated in this project, CC0-equivalent).
* Optional dialogue via the local macOS ``say`` TTS (no network, no cost).
* Writes a WAV whose length equals the video duration exactly, and muxes
  with FFmpeg.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import wave
from pathlib import Path

import numpy as np

from config import settings
from src.agents.motion import Timeline
from src.schemas.scene import SceneSpec
from src.utils.agent_base import Agent

SR = 48000
LICENSE = "procedurally synthesized in this project (numpy); no third-party samples"


def _env(n, attack=0.002, decay=0.15):
    t = np.arange(n) / SR
    a = np.clip(t / attack, 0, 1)
    return a * np.exp(-t / decay)


def synth(kind: str, rng: np.random.Generator, duration: float | None = None) -> np.ndarray:
    if kind == "engine":
        dur = max(0.5, min(duration or 3.0, 20.0))
        n = int(dur * SR)
        t = np.arange(n) / SR
        f = 55 + 25 * np.clip(t / dur, 0, 1)            # rev up slowly over the action
        ph = 2 * np.pi * np.cumsum(f) / SR
        x = (np.sin(ph) + 0.5 * np.sin(2 * ph) + 0.25 * np.sin(3 * ph)
             + 0.15 * np.convolve(rng.normal(0, 1, n), np.ones(60) / 60, mode="same"))
        fade = np.minimum(1.0, np.minimum(t / 0.3, (dur - t) / 0.4))
        x = x * np.clip(fade, 0, 1) * 0.5
        return (x / (np.max(np.abs(x)) + 1e-9) * 0.6).astype(np.float32)
    if kind == "whoosh" and duration:
        n = int(max(0.6, min(duration, 4.0)) * SR)
        noise = np.convolve(rng.normal(0, 1, n), np.ones(40) / 40, mode="same")
        x = noise * np.sin(np.linspace(0, np.pi, n)) ** 2 * 3
        return (x / (np.max(np.abs(x)) + 1e-9)).astype(np.float32)
    if kind in ("impact", "thud"):
        n = int(0.45 * SR)
        t = np.arange(n) / SR
        f = 150 * np.exp(-t * 9) + 45
        body = np.sin(2 * np.pi * np.cumsum(f) / SR) * _env(n, 0.001, 0.12)
        click = rng.normal(0, 1, n) * _env(n, 0.0005, 0.012)
        x = body + 0.6 * click if kind == "impact" else body
    elif kind == "bounce":
        n = int(0.35 * SR)
        t = np.arange(n) / SR
        f = 420 * np.exp(-t * 5) + 160
        x = np.sin(2 * np.pi * np.cumsum(f) / SR) * _env(n, 0.001, 0.08)
        x += 0.3 * rng.normal(0, 1, n) * _env(n, 0.0005, 0.006)
    elif kind == "whoosh":
        n = int(0.6 * SR)
        noise = rng.normal(0, 1, n)
        noise = np.convolve(noise, np.ones(40) / 40, mode="same")
        x = noise * np.sin(np.linspace(0, np.pi, n)) ** 2 * 3
    elif kind == "footstep":
        n = int(0.15 * SR)
        x = rng.normal(0, 1, n) * _env(n, 0.001, 0.02)
        x = np.convolve(x, np.ones(12) / 12, mode="same") * 2
    else:  # roll
        n = int(0.8 * SR)
        x = np.convolve(rng.normal(0, 1, n), np.ones(200) / 200, mode="same") * 6 * _env(n, 0.05, 0.5)
    return (x / (np.max(np.abs(x)) + 1e-9)).astype(np.float32)


# ---------------------------------------------------------------- background music
_NOTE = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
MOODS = {   # tempo (bpm), chord roots as (note, minor?), arpeggio on?
    "calm":     (72,  [("C", 0), ("A", 1), ("F", 0), ("G", 0)], False),
    "playful":  (104, [("G", 0), ("D", 0), ("E", 1), ("C", 0)], True),
    "upbeat":   (120, [("D", 0), ("G", 0), ("A", 0), ("G", 0)], True),
    "dramatic": (80,  [("A", 1), ("F", 0), ("C", 0), ("G", 0)], False),
}


def _hz(semitones_from_a3: float) -> float:
    return 220.0 * 2 ** (semitones_from_a3 / 12)


def _tone(f: float, n: int, attack: float, release: float, harmonics=(1.0, 0.3, 0.12)) -> np.ndarray:
    t = np.arange(n) / SR
    x = sum(a * np.sin(2 * np.pi * f * (k + 1) * t) for k, a in enumerate(harmonics))
    env = np.minimum(1.0, t / attack) * np.minimum(1.0, np.maximum(0.0, (n / SR - t) / release))
    return x * env


def synth_music(mood: str, duration: float) -> tuple[np.ndarray, dict]:
    """Soft procedural music bed. Every note has a slow attack (>= 60 ms) so the bed
    adds no sharp transients that could be mistaken for, or mask, sound-effect onsets."""
    bpm, prog, arp = MOODS[mood]
    n = int(duration * SR)
    out = np.zeros(n, np.float32)
    bar = 4 * 60.0 / bpm
    b = 0
    while b * bar < duration:
        root, minor = prog[b % len(prog)]
        r = _NOTE[root] - 9                                   # semitones from A3
        chord = [r, r + (3 if minor else 4), r + 7]
        i0 = int(b * bar * SR)
        m = min(n - i0, int((bar + 0.4) * SR))                 # small overlap = legato pads
        if m <= 0:
            break
        pad = sum(_tone(_hz(c) * d, m, 0.35, 0.4) for c in chord for d in (0.997, 1.003)) * 0.12
        bass = _tone(_hz(r - 12), m, 0.12, 0.4, (1.0, 0.2)) * 0.25
        out[i0:i0 + m] += (pad + bass).astype(np.float32)
        if arp:                                               # gentle 8th-note arpeggio
            step = 60.0 / bpm / 2
            for k in range(8):
                j0 = i0 + int(k * step * SR)
                if j0 >= n:
                    break
                note = chord[k % 3] + 12
                q = min(n - j0, int(step * 1.6 * SR))
                out[j0:j0 + q] += (_tone(_hz(note), q, 0.06, step * 0.9, (1.0, 0.15)) * 0.10).astype(np.float32)
        b += 1
    out = np.convolve(out, np.ones(8) / 8, mode="same").astype(np.float32)   # soften highs
    t = np.arange(n) / SR
    out *= np.minimum(1.0, np.minimum(t / 1.0, (duration - t) / 1.0)).clip(0, 1)
    out /= (np.max(np.abs(out)) + 1e-9)
    return out, {"mood": mood, "tempo_bpm": bpm, "chords": [f"{c}{'m' if mi else ''}" for c, mi in prog]}


def duck_curve(n: int, windows: list[tuple[float, float]], depth: float = 0.35, ramp: float = 0.15) -> np.ndarray:
    """Gain curve that lowers the music to `depth` during dialogue windows."""
    g = np.ones(n, np.float32)
    t = np.arange(n) / SR
    for a, b in windows:
        inside = np.clip(np.minimum((t - (a - ramp)) / ramp, ((b + ramp) - t) / ramp), 0, 1)
        g = np.minimum(g, 1 - (1 - depth) * inside)
    return g


def write_wav(path: Path, x: np.ndarray) -> None:
    x = np.clip(x, -1, 1)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((x * 32767).astype("<i2").tobytes())


def tts_say(text: str, out_wav: Path) -> Path:
    say = shutil.which("say")
    if not say:
        raise RuntimeError("macOS 'say' not available")
    aiff = out_wav.with_suffix(".aiff")
    subprocess.run([say, "-o", str(aiff), text], check=True, timeout=60)
    subprocess.run([settings.FFMPEG_BIN, "-y", "-loglevel", "error", "-i", str(aiff),
                    "-ar", str(SR), "-ac", "1", str(out_wav)], check=True, timeout=60)
    return out_wav


def read_wav(path: Path) -> np.ndarray:
    with wave.open(str(path)) as w:
        d = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float32) / 32767
    return d


def mux(frames_dir: Path, wav: Path, fps: int, duration: float, out_mp4: Path) -> dict:
    cmd = [settings.FFMPEG_BIN, "-y", "-loglevel", "error",
           "-framerate", str(fps), "-start_number", "1", "-i", str(frames_dir / "f_%04d.png"),
           "-i", str(wav), "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20",
           "-c:a", "aac", "-b:a", "160k", "-t", f"{duration:.3f}", str(out_mp4)]
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    if p.returncode != 0:
        raise RuntimeError(f"ffmpeg mux failed: {p.stderr[-800:]}")
    return {"cmd": " ".join(cmd), "mp4": str(out_mp4)}


class AudioAgent(Agent):
    name = "audio"
    role = "Anchor sound events to animation events, synthesize SFX/dialogue, export synced audio"
    uses_llm = False
    allowed_tools = frozenset({"synth_sfx", "synth_music", "tts_local", "write_wav", "ffmpeg_mux"})
    max_attempts = 2
    timeout_s = 300

    CONTACT_COMPAT = {"impact": {"impact", "thud"}, "thud": {"thud", "impact", "bounce"},
                      "bounce": {"bounce", "thud"}}

    def anchor(self, spec: SceneSpec, tl: Timeline) -> list[dict]:
        """Contact sounds -> matching animation contact events; continuous sounds
        (roll/whoosh/footstep) -> start of their linked action; else planner time."""
        sound_events = [e for e in tl.events if e.sound]
        starts = {e.action_id: e for e in tl.events if e.type == "action_start"}
        ends = {e.action_id: e for e in tl.events if e.type == "action_end"}
        used = set()
        out = []
        # contact sounds first so continuous sounds can never steal their anchors
        order = sorted(spec.audio_events, key=lambda e: e.type.value not in self.CONTACT_COMPAT)
        for ev in order:
            cand, how, t, dur = None, "planner_time", ev.time, None
            compat = self.CONTACT_COMPAT.get(ev.type.value)
            if compat:
                pool = [e for e in sound_events if e.sound in compat and e.id not in used]
                if ev.linked_action:
                    c = [e for e in pool if e.action_id == ev.linked_action]
                    if c:
                        cand = min(c, key=lambda e: abs(e.time - ev.time)); how = "linked_action_contact"
                if cand is None:
                    c = [e for e in pool if abs(e.time - ev.time) <= 1.5]
                    if c:
                        cand = min(c, key=lambda e: abs(e.time - ev.time)); how = "nearest_contact_same_type"
                if cand:
                    used.add(cand.id); t = cand.time
            elif ev.linked_action and ev.linked_action in starts:
                cand = starts[ev.linked_action]; how = "linked_action_start"; t = cand.time
                if ev.linked_action in ends:
                    dur = ends[ev.linked_action].time - t
            out.append({"id": ev.id, "type": ev.type.value, "planned_time": ev.time,
                        "time": round(t, 4), "frame": spec.t2f(t), "anchored_to": cand.id if cand else None,
                        "anchor_method": how, "offset_from_plan_s": round(t - ev.time, 4),
                        "volume": ev.volume, "derived": False,
                        "duration": None if dur is None else round(dur, 3)})
        # every physical contact should be audible: add sounds the planner omitted
        for e in sound_events:
            if e.id not in used:
                out.append({"id": f"derived_{e.id}", "type": e.sound, "planned_time": None,
                            "time": e.time, "frame": e.frame, "anchored_to": e.id,
                            "anchor_method": "derived_from_animation", "offset_from_plan_s": None,
                            "volume": 0.8, "derived": True})
                self.logger.log(self.name, "derived_sound", msg=f"{e.sound} at {e.time:.2f}s for {e.id}")
        return sorted(out, key=lambda x: x["time"])

    def run(self, payload: dict):
        spec: SceneSpec = payload["spec"]
        tl: Timeline = payload["timeline"]
        out_dir: Path = payload["out_dir"]
        events = self.anchor(spec, tl)
        n = int(round(spec.n_frames / spec.fps * SR))
        mix = np.zeros(n, dtype=np.float32)
        rng = np.random.default_rng(7)
        for ev in events:
            x = self.tool("synth_sfx", ev["type"], rng, ev.get("duration")) * ev["volume"]
            i0 = int(round(ev["time"] * SR))
            seg = x[: max(0, n - i0)]
            mix[i0:i0 + len(seg)] += seg
        dialogue = []
        for i, d in enumerate(spec.dialogue):
            try:
                w = self.tool("tts_local", d.text, out_dir / f"dialogue_{i}.wav")
                x = read_wav(w) * 0.9
                i0 = int(round(d.start_time * SR))
                seg = x[: max(0, n - i0)]
                mix[i0:i0 + len(seg)] += seg
                dialogue.append({"speaker": d.speaker, "text": d.text, "start_time": d.start_time,
                                 "duration_s": round(len(x) / SR, 3), "engine": "macOS say"})
            except Exception as e:  # noqa: BLE001
                self.fallback(f"dialogue line {i} skipped: {e}")
        music_meta = None
        if spec.background_music:
            try:
                mus, info = self.tool("synth_music", spec.background_music.value, n / SR)
                windows = [(d["start_time"], d["start_time"] + d["duration_s"]) for d in dialogue]
                mus = mus[:n] * spec.music_volume * duck_curve(n, windows)
                mix += mus
                stem = out_dir / "music_stem.wav"
                self.tool("write_wav", stem, mus)
                music_meta = {**info, "volume": spec.music_volume, "ducked_windows": windows,
                              "stem": str(stem), "license": LICENSE}
            except Exception as e:  # noqa: BLE001
                self.fallback(f"background music skipped: {e}")
        peak = float(np.max(np.abs(mix))) if n else 0.0
        if peak > 0.98:
            mix *= 0.98 / peak
        wav = out_dir / "audio.wav"
        self.tool("write_wav", wav, mix)
        meta = {"wav": str(wav), "sample_rate": SR, "duration_s": n / SR,
                "events": events, "dialogue": dialogue, "music": music_meta, "license": LICENSE}
        (out_dir / "audio_events.json").write_text(json.dumps(meta, indent=2))
        self.metric("n_sound_events", len(events))
        return meta
