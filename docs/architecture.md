# Architecture — Agentic 3D Audiovisual Scene Generation

Approved title (proposal, 10/9/2026): *End-to-End Audiovisual Generation Using Animatable 3D Assets*.
Current implementation title: *Agentic 3D Audiovisual Scene Generation*.

## 1. Design principle: specification → harness → verification → control

The proposal (§3, §5) frames the system as an agentic engineering pipeline with four
responsibilities. They map onto the code like this:

| Responsibility | Where it lives |
|---|---|
| **Specification** | `src/schemas/scene.py`: one validated `SceneSpec` (objects, relations, actions, sounds, dialogue, camera, acceptance criteria) is the single source of truth. Closed vocabularies, cross-reference checks, no executable content. |
| **Harness** | `src/utils/agent_base.py`: every agent has a role, typed input/output, an explicit tool allow-list (`self.tool()` raises `ToolPermissionError` otherwise), attempt and timeout limits, and JSONL logging. External systems (OpenAI, Kaggle CLI, Blender, FFmpeg) are reached only through registered tools. |
| **Verification** | `src/agents/verification.py`: nine separate check groups (pipeline, spec, assets, scene, spatial, temporal, audio-sync, video, semantic). Checks run against *measured* data (Blender ground-truth report, decoded MP4 audio), not against the plan. |
| **Control** | `src/orchestrator.py` and `src/utils/openai_client.py`: billable calls need an explicit `--allow-billable` and pass a persisted budget ledger with an image cap. Kaggle submissions are capped at 2 per job, with job timeouts and bounded retries. A fallback ladder records every substitution. A content guardrail (`src/utils/safety.py`) moderates the prompt and the planned scene text, and stops on refusals or image-safety blocks. |

## 2. Data flow

```
prompt ──► [1 Scene Planner · LLM] ──► SceneSpec (validated; repair loop ≤3)
                                         │
             ┌───────────────────────────┤
             ▼                           ▼
 [2 Asset Generation]            (primitives requested by planner)
   OpenAI Image API, cache, alpha mask, TripoSR preprocessing
             │ images (sha256)
             ▼
 [3 Reconstruction] ── KaggleRunner ──► private dataset version ─► private GPU kernel (TripoSR)
             │◄────────── meshes + report.json (job_id, input hashes, timings, GPU memory)
             ▼
 [4 Scene Builder · layout]  bbox normalisation → scene-graph layout solver → camera framing
             ▼
 [5 Animation]  analytic motion primitives → per-frame transforms + timed contact events
             ▼
 [6 Audio]  sounds anchored to animation events → procedural SFX / local TTS → WAV (exact duration)
             ▼
 [4 Scene Builder · render]  Blender (headless) executes the data-only build plan:
             import / normalise / decimate / materials / rig / keyframes / camera / lights,
             saves .blend, preview, PNG frames, ground-truth scene report
             ▼
 FFmpeg mux (H.264 + AAC) ─► final.mp4
             ▼
 [7 Verification] ─► run_summary.json + evaluation_report.md
```

## 3. Agents

| # | Agent | LLM reasoning? | Allowed tools | Limits | Output |
|---|---|---|---|---|---|
| 1 | Scene Planner | **Yes** (OpenAI Structured Outputs, `gpt-5-mini`) | `openai_structured`, `billing_charge` | ≤3 schema-repair attempts, 300 s | `SceneSpec` |
| 2 | Asset Generation | No (image model is generative, but the decisions are deterministic templates) | `openai_image`, `billing_charge` | image cap, cache first | images + metadata |
| 3 | Reconstruction | No | `kaggle_check`, `kaggle_run_job`, `kaggle_rig_job` (UniRig) | ≤2 submissions, 3600 s job timeout, quota check | meshes + provenance |
| 4 | Scene Builder | No | `measure_mesh`, `run_blender` | Blender timeout 900 s | layout, build plan, Blender report |
| 5 | Animation | No | – (pure computation) | 60 s | timeline + events |
| 6 | Audio | No | `synth_sfx`, `tts_local`, `write_wav`, `ffmpeg_mux` | 2 attempts | WAV + event table |
| 7 | Verification | Optional (vision LLM judge for the semantic group only, billable, opt-in) | `ffprobe`, `decode_audio`, `vlm_judge` | 600 s | report |

Only the Scene Planner, and the Verification Agent's optional semantic judge, perform
genuine LLM reasoning. The other components are deterministic tool agents. This is
deliberate: anything the system later has to verify geometrically (placement, timing,
sync) is computed deterministically rather than left to a generative model.

## 4. Borrowed methods vs. our engineering

| Borrowed (prior work) | Our implementation |
|---|---|
| **SceneCraft** (Hu et al., ICML 2024): LLM turns a description into a scene graph of objects and spatial relations, which drives Blender via Python; scene verification. | The LLM fills a closed-vocabulary JSON schema only and never writes code. The scene graph is solved by a deterministic bounding-box layout solver (`src/agents/layout.py`) instead of SceneCraft's LLM-written layout code and visual-feedback loop. Relations are re-verified on measured Blender bounding boxes. |
| **TripoSR** (Tochilkin et al., 2024): feed-forward single-image → triplane NeRF → mesh via marching cubes; reference preprocessing (foreground ratio 0.85, grey background). | Batch execution on Kaggle GPUs through the Kaggle CLI, with input hashing, a job-id match, and compatibility shims for the 2026 Kaggle image (see implementation.md). Outputs are cached by input hash. |
| Generic image-generation API (OpenAI) | Reconstruction-friendly prompt template, transparent background, and local TripoSR-style preprocessing. |
| — | **Analytic motion model**: no-slip rolling, causal kick→roll anchoring, bounce contacts. **Event-anchored audio**: sound times come from the animation, not the planner. **Procedural 3-bone rig** (experimental) for reconstructed meshes. **Multi-group verification** including measured audio-onset sync. |
