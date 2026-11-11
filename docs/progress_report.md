# CSC493 Progress Report

**Project (approved title):** End-to-End Audiovisual Generation Using Animatable 3D Assets
**Working title of the implementation:** Agentic 3D Audiovisual Scene Generation
**Team:** Kaung Myat Kyaw (ID 69130700904), sole member
**Report date:** 11 November 2026 · Proposal date: 10 September 2026

> Scope note: the MVP below is a *reduced-complexity implementation* of the approved
> proposal. Reductions are listed in §4. There is no record of the advisor approving
> these reductions, so they should be discussed at the progress meeting.

## 1. Completed work (with evidence)

| Proposal item | Status | Evidence |
|---|---|---|
| Scope (a) Extract objects, actions, scene info and timing from the prompt; objective (a) | **Done**: LLM Scene Planner with Structured Outputs; closed-vocabulary schema incl. relations, sounds, dialogue, camera, acceptance criteria; schema-repair loop | `src/agents/scene_planner.py`; 5 planning calls over 4 distinct prompts, all valid on the first attempt |
| Scope (b) 2D image generation per object | **Done**: OpenAI `gpt-image-1-mini`, transparent background, cached | 6 images, `docs/evidence/m3_triposr_inputs.png` |
| Scope (c) Image → 3D with an existing model | **Done**: TripoSR on Kaggle T4 through the Kaggle CLI (private dataset + private kernel), with compatibility shims for the current Kaggle image | 3 successful jobs (1 failed and was diagnosed), 6 meshes; `docs/evidence/m4_triposr_nerf_views.png` |
| Scope (d) Convert assets into movable or rigged objects *using an existing model* | **Partial**: all assets are animatable as objects; an *experimental procedural* 3-bone rig deforms reconstructed meshes (measured 0.52 m deformation). No existing rigging model (UniRig / Puppeteer) integrated yet. | `build_scene.py: add_procedural_rig`; Test 2 report |
| Scope (e) Automatic scene construction, animation, camera control, rendering in Blender | **Done (basic)**: deterministic layout from the scene graph, 6 action types, tracking camera, EEVEE render, `.blend` saved | 3 test scenes + baseline |
| Scope (f) Dialogue and sound-effect generation and sync | **Partial**: SFX synthesized and anchored to animation events, sync measured at ≤ 2 ms. Dialogue (local TTS) verified in the final video (run t6_dialogue). Optional background music is implemented in four moods, ducked under speech, and verified in the final mix (runs t7, t8). | `audio_events.json`; audio_sync checks |
| Objective (d) Evaluation (semantic, temporal, resources, reliability, A/V sync) | **Done for 4 prompts**: 9-group automatic verification incl. measured A/V onset and an LLM frame judge (judge found to be noisy; repeated 3× per scene) | `docs/evaluation.md` |
| Objective (e) CPU-only / minimal-GPU feasibility | **Open, not addressed**: the implementation relies on OpenAI APIs and a Kaggle cloud GPU, so no low-resource claim is made. Local-only operation has not been evaluated. | – |
| Expected benefits (f)–(h): controlled harness, verification, execution controls | **Done**: tool allow-lists, step/attempt limits, timeouts, billing gate, fallback ladder, JSONL logs | `docs/architecture.md` |

**Definition-of-done status for the MVP:**
- prompt accepted ✔
- valid scene JSON ✔
- real OpenAI image ✔
- real TripoSR mesh made on Kaggle ✔
- mesh imported into Blender ✔
- automatic layout ✔
- animation ✔
- synchronized sound ✔
- MP4 ✔
- `.blend` ✔
- logs and artifacts preserved ✔
- evaluation report ✔
- reproducible instructions (README) ✔

All of these were demonstrated in the Level 1 runs `20261111-112950_t2_robot_kick_full` and `20261111-115303_t4_bounce_spin_full`. Those runs also exposed defects, which were then fixed and re-verified; see evaluation.md.

## 2. Individual contributions

Single-member project. Kaung Myat Kyaw is responsible for the proposal, the design
decisions, the Kaggle/OpenAI accounts and budget authorization, and the review of results.
The implementation, debugging and documentation in this repository were produced with an AI
coding assistant (Claude Code), directed and reviewed by the student. *(Edit this
paragraph to reflect your own account and the course's AI-use policy.)*

## 3. Known problems

1. Single-view reconstruction of simple smooth shapes (a ball) is lumpy. Test 1 failed the v1 semantic judge.
2. Procedural rig weights are bounding-box heuristics; the deformation is coarse on thin humanoids.
3. The evaluation set is small (4 prompts). Semantic judgement is by one LLM, which proved noisy and prompt-sensitive (evaluation §3).
4. Rendering time (≈ 0.4–1.0 s per frame on the laptop) dominates local run time.

## 4. Differences from the approved proposal

| Proposal | Current implementation | Reason |
|---|---|---|
| Compact instruction-tuned LM (e.g. Qwen2.5-Coder) for parsing | OpenAI `gpt-5-mini` via API | Faster to integrate; schema-constrained decoding. A local small model is a possible later swap. |
| SDXL-type image model | OpenAI image API | No local GPU needed; transparent backgrounds simplify reconstruction |
| Existing rigging model (UniRig / Puppeteer) | UniRig on Kaggle T4 (learned skeleton + skinning), procedural 3-bone rig as fallback | — |
| Dialogue, SFX, optional background music via audio models | Procedural SFX; local TTS dialogue path; no BGM | MVP scope |
| Camera movement | Static or tracking camera | MVP scope |
| Low-resource, CPU-only or minimal-GPU operation (objective (e)) | Cloud APIs (OpenAI) and a cloud GPU (Kaggle) | Fastest path to a working end-to-end MVP; objective (e) to be revisited with the advisor |

## 5. Remaining work and proposed timeline

The timeline is relative to this report. Dates should be aligned with the course calendar,
which is not available in the repository.

| Week | Work |
|---|---|
| +1 | Sphericity / shape-fidelity check with primitive fallback; planner guidance for geometric primitives; enlarge the prompt set to ≥ 10 prompts |
| +2 | ~~Integrate an existing rigging model on Kaggle~~ (done: UniRig, 11 Nov); extend learned rigging to more characters and walk cycles |
| +3 | Dialogue end-to-end test (TTS) and optional background music; simple camera moves (orbit / dolly) |
| +4 | Comparison against a direct text-to-video baseline (qualitative); decide with the advisor whether objective (e), CPU-only / minimal-GPU operation, is kept, and if so, test a local-model path |
| +5 | Final evaluation (repeated runs, human ratings if possible), final report and presentation |
