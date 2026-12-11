# Agentic 3D Audiovisual Scene Generation

CSC493 Information Systems & Applications class project, KMUTT.
Approved proposal title: *End-to-End Audiovisual Generation Using Animatable 3D Assets*
(`docs/original_proposal.pdf`).

A natural-language prompt goes in; a short animated, low-poly 3D scene with synchronized sound comes out as an MP4, along with a Blender project and verification reports.

```
prompt → Scene Planner (LLM, structured outputs) → validated scene graph
       → OpenAI image per object → TripoSR on Kaggle GPU → meshes
       → deterministic layout → analytic animation → event-anchored audio
       → Blender (headless EEVEE) → FFmpeg MP4 → multi-group verification
```

See `docs/architecture.md` (design), `docs/implementation.md` (details and shims),
`docs/evaluation.md` (measured results), `docs/progress_report.md`, `docs/presentation_outline.md`.

## New in December 2026: LLM-written actions, camera moves, Claude camera agent

- **Custom actions written by an LLM, sandboxed.** An action of type `custom` (for example "a
  standing backflip" or "hop in a zig-zag") is turned into a pure `motion(p, ctx)` function by
  Claude (`src/agents/motion_coder.py`). The function goes through an AST allow-list, then runs in
  an isolated `python -I` subprocess with CPU, memory and file limits. Its samples are checked:
  finite, smooth (no teleporting), bounded, above the ground. Only the numbers reach Blender, as
  keyframes, and verification checks that Blender follows them.
- **Camera moves.** `static`, `track`, `pan`, `orbit`, `dolly_in`, `dolly_out`, `crane`
  (`CameraSpec.move`). Each move is measured in Blender by the `camera` verification group.
- **Claude camera agent** (`src/agents/camera_agent.py`). Chooses preset + move through four
  least-privilege tools (3 read, 1 write, no send). Has a step limit, a per-run and global USD
  cap, and a kill switch (`src/utils/claude_client.py`). Spec, harness, a 26-case evaluation,
  failure analysis and audited usage are in `docs/camera_agent/`.

```bash
ant auth login                       # Claude API sign-in (or set ANTHROPIC_API_KEY)
.venv/bin/python -m src.main --spec scenes/robot_backflip_orbit.json --no-kaggle --allow-claude
.venv/bin/python -m src.main --spec scenes/robot_kick_unirig.json --no-kaggle --allow-claude --camera-agent
.venv/bin/python scripts/eval_camera_agent.py            # 26-case evaluation (billed, capped)
.venv/bin/python scripts/eval_camera_agent.py --blender outputs/camera_agent_eval/<run>   # Blender re-check, free
```

Claude spend is capped by `CLAUDE_BUDGET_USD` (default 50) and logged with request ids in
`outputs/claude_ledger.json` and `outputs/claude_usage.jsonl`. Create `outputs/CLAUDE_KILL` (or set
`CLAUDE_KILL=1`) to stop all Claude calls.

## Requirements (as verified on the development machine)

| Component | Version used |
|---|---|
| macOS (Apple Silicon) | 15.3.1 |
| Python | 3.14 (venv) |
| Blender | 5.3.0 (`brew install --cask blender`) |
| FFmpeg / ffprobe | 7.1.1 |
| Kaggle CLI | 2.2.4 (OAuth login) |
| OpenAI Python SDK | 3.49.0 |
| Anthropic Python SDK / `ant` CLI | 2.20.0 / 2.19.0 |

Kaggle side (recorded by the job report): Tesla T4, torch 2.11 + CUDA 13, transformers 5.20.

## Setup

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env        # add OPENAI_API_KEY
kaggle auth login           # or existing ~/.kaggle credentials
```

The Kaggle account needs phone verification (for GPU and internet access in notebooks). The input dataset and the kernel are always created **private**.

## Run

```bash
# Full pipeline from a prompt (authorizes billable OpenAI calls for this run;
# --judge adds the optional vision-LLM semantic check)
.venv/bin/python -m src.main --prompt "A robot approaches a ball and kicks it." --allow-billable --judge --name robot_kick

# Re-run from an existing scene JSON, cached images/meshes only, no paid calls
.venv/bin/python -m src.main --spec outputs/m2_planner/test3_spec.json --no-kaggle --name chair_table

# Unit tests (no network, no Blender)
.venv/bin/python -m pytest -q
```

Each run writes `outputs/<timestamp>_<name>/` containing `scene_spec.json`, `assets.json`,
`layout.json`, `build_plan.json`, `audio.wav`, `audio_events.json`, `<scene>.blend`,
`preview.png`, `final.mp4`, `blender_report.json`, `run_log.jsonl`, `agent_*.json`,
`run_summary.json` and `evaluation_report.md`.

## Cost controls

- No OpenAI call is made without `--allow-billable`.
- `outputs/billing_ledger.json` keeps a cumulative estimated spend. The `--budget` cap (default $2) and image cap (`--max-images`, default 8) are enforced before every call.
- Images are cached by `(model, quality, size, prompt)`. Meshes are cached by input-image SHA-256, so unchanged inputs never trigger a new Kaggle job.
- Kaggle: one batched job per run, at most 2 submissions, a 1-hour timeout, and a GPU-quota check before submitting.

## Content guardrail

- The prompt is moderated before planning, and every planner-written text field after planning. This uses OpenAI's free moderation endpoint, with a small local keyword screen if the endpoint is unavailable.
- A planner refusal or an image-safety block stops the run, with no retry and no primitive fallback.
- Blocked runs still write `run_summary.json` and `evaluation_report.md`, listing the stage and categories.

See `docs/implementation.md` §11.

## Honesty conventions

- `assets.json` and the evaluation report state each object's provenance: `triposr_kaggle` (new reconstruction), `triposr_kaggle_cached` (earlier reconstruction of the identical image), `existing_library_mesh`, or `procedural_primitive`.
- Object-level transform animation and skeletal deformation are reported separately (`max_skeletal_deformation_m`).
- Semantic correctness is never inferred from file existence. It is either judged by a vision LLM, clearly labelled as a model judgement, or reported as *not established*.
