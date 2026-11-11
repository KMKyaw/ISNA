# Evaluation (measured on 2026-11-11)

All numbers come from saved artifacts: `outputs/*/run_summary.json`, `evaluation_report.md`,
`blender_report.json`, `assets/meshes/kaggle_jobs/*_result.json`,
`outputs/billing_ledger.json` and `docs/evidence/judge_repeat.json`. Copies of the key files
are in `docs/evidence/runs/`. OpenAI cost is the budget gate's conservative per-call estimate
(marked *est.*), not an invoice.

## 1. Runs used

| Run | Purpose | Fallback level |
|---|---|---|
| `20261111-112950_t2_robot_kick_full` | **Complete Level 1 pipeline from the prompt** (Test 2): new plan → new image → new Kaggle TripoSR job → Blender → audio → MP4 → verification | L1 (robot) |
| `20261111-115303_t4_bounce_spin_full` | **Second Level 1 run**, with a prompt not used during development (generality check) | L1 (truck) |
| `20261111-120516_t1_ball_cube_final` | Test 1 final, from its planner spec | L2 cached reconstruction |
| `20261111-120923_t2_robot_kick_final` | Test 2 final (same spec as the L1 run, after the defect fixes) | L2 |
| `20261111-121329_t3_chair_table_final` | Test 3 final | L2 (two meshes) |
| `20261111-121758_t4_bounce_spin_final` | Test 4 final (after the layout and alignment fixes) | L2 |
| `20261111-124147_t5_flying_car_full` | **Third Level 1 run**: a multi-stage prompt given after the first deck was built (new actions `orbit`, `fly`) | L1 (barnhouse, car) |
| `20261111-124905_t5_flying_car_final` | Same spec after two render/verifier fixes | L2 |
| `…_baseline` (M1) | Primitive-only renderer baseline | L4 by design |

"L2 cached" means the mesh is a real TripoSR reconstruction made earlier today for the
identical input image (SHA-256 match). It was not re-run on Kaggle, to save GPU quota.
Each final run re-executes layout, animation, audio, Blender render, mux and verification
with the latest code.

## 2. Per-test results

| Metric | T1 red ball → blue cube | T2 robot approaches & kicks ball | T3 chair beside table | T4 ball bounces ×3 next to spinning truck |
|---|---|---|---|---|
| Planning (gpt-5-mini) | ✔ 1 attempt, 16.4 s | ✔ 1 attempt, 17.0 s (L1 run) | ✔ 1 attempt, 7.8 s | ✔ 1 attempt, 16.4 s (L1 run) |
| Asset types chosen | ball = generated, cube = primitive | robot = generated + rig, ball = primitive | chair, table = generated | truck = generated, ball = primitive |
| Image generation | ✔ 15.7 s | ✔ 14.6 s | ✔ 14.4 s, 12.2 s | ✔ 14.8 s |
| TripoSR on Kaggle T4 | ✔ job 91bdbf | ✔ job 9a1d18 | ✔ job 91bdbf | ✔ job e84309 |
| Faces raw → decimated | 116,872 → 12,000 | 71,368 → 12,000 | 49,332 / 60,436 → 12,000 | 107,884 → 12,000 |
| Tilt corrected (stable pose) | 12.7° | 11.8° | 12.7° / 10.6° | 19.0° |
| Mesh import | ✔ | ✔ + procedural rig | ✔ ×2 | ✔ |
| Spatial (measured bboxes, frame 1) | left_of ✔ | left_of ✔ | beside ✔ | beside ✔, left_of ✔ |
| Animation checks | roll ✔ | approach end-gap 0.05 m ✔; ball 0.000 m before contact, 3.00 m after ✔; skeletal deformation 0.518 m, foot moves forward | static drift 0.0000 m ✔ | bounce lift 0.23 m ✔; spin 719.9° vs 720° ✔ |
| Audio sync (onset in MP4 vs animation event) | 2.0 ms (impact re-anchored 1.0 s → 2.0 s) | 0.0 ms | n/a (no sounds planned) | 0.7 / 1.3 / 0.0 ms (3 bounces) |
| Video | H.264 640×480, 24 fps, 144 frames, A/V 6.000 s | same | same | same |
| Peak GPU memory | 2,379.5 MB | 2,379.5 MB | 2,379.5 MB | 2,379.5 MB |
| Errors / fallbacks in final run | none (L2) | none (L2) | none (L2) | none (L2) |

Automatic verification groups in the final runs (passed/total). The semantic group is reported separately in §3.

| Group | T1 | T2 | T3 | T4 |
|---|---|---|---|---|
| pipeline | 6/6 | 6/6 | 6/6 | 6/6 |
| spec | 1/1 | 1/1 | 1/1 | 1/1 |
| assets | 3/3 | 3/3 | 4/4 | 3/3 |
| scene (imported, in view, above ground) | 8/8 | 8/8 | 8/8 | 8/8 |
| spatial | 1/1 | 1/1 | 1/1 | 2/2 |
| temporal | 4/4 | 6/6 | 4/4 | 4/4 |
| audio_sync | 1/1 | 1/1 | n/a | 3/3 |
| video | 7/7 | 7/7 | 7/7 | 7/7 |

### T5: “A car driving around the barnhouse and then fly up into the air as a flying car”

Planner output (8 s): barnhouse (6 m, generated), car (4 m, generated, category vehicle),
`orbit` 360° around the barnhouse at 0–5 s with an engine sound, then `fly` climbing 8 m and
moving 6 m forward at 5–8 s with a whoosh at take-off.

| Metric | Result |
|---|---|
| Reconstruction | ✔ job `2cf168`, 2 meshes (124,404 and 148,310 faces → 12,000) |
| Orbit sweep (measured around the barn centre) | 357.5° vs 360° |
| Orbit clears the barn | minimum footprint gap 0.46 m |
| Faces direction of travel | median heading error 10.8° over 19 moving samples |
| Fly altitude | lowest point reaches 7.99 m (requested 8 m) |
| Spatial | `right_of` ✔, `near` ✔ (gap 1.74 m against the requested 2.0 m) |
| Video | H.264 640×480, 24 fps, 192 frames |
| LLM judge (v2) | overall matches; 4 criteria satisfied, 2 audio criteria not visually verifiable |
| Full L1 run | 386.2 s (plan 17.6, images 30.8, Kaggle 181.3, render 140.2, verification 14.4) |

In the first L1 run, the `near` check failed. The defect was in the verifier: it used a fixed
1.5 m limit and ignored the requested 2.0 m gap. The render also showed the ground plane's
edge, and the camera left most of the frame as empty sky. All three were fixed in the final run.

### T6: dialogue (robot-kick spec plus two spoken lines, cached assets)

Run `20261111-144754_t6_dialogue`. All groups pass. The impact sound is at the kick
contact (0.0 ms error). Speech is present in the decoded MP4 audio at 0.30 s for 0.93 s
(RMS 0.081, against 0.000 before the line) and at 3.60 s for 0.43 s (RMS 0.072). TTS: macOS `say`.

### T7 and T8: background music (cached assets)

| Run | Music | Result |
|---|---|---|
| `20261111-150825_t7_dialogue_music` | playful, 104 bpm, under the T6 dialogue | all groups pass; stem gain in mix 0.97; music under speech at 0.31 of its prior level; both lines detected; impact 0.0 ms |
| `20261111-151051_t8_flying_car_music` | upbeat, 120 bpm, with the engine and whoosh | all groups pass; stem gain in mix 0.99 |

### T9 and T10: learned rigging (UniRig)

| Run | What | Result |
|---|---|---|
| `20261111-153722_t9_unirig` | robot kick with dialogue and music, UniRig rig from job `bb394c` | all groups pass; 22 bones; kick chain bone_14–17; deformation 0.494 m; foot forward 0.270 m |
| `20261111-154023_t10_unirig_pipeline` | same spec, rig cache removed; the pipeline submitted UniRig job `83f306` itself (254 s) | all groups pass (temporal 8/8); identical deformation and foot motion |

## 3. Semantic judgement (vision LLM, frames only)

The judge (`gpt-5-mini`) sees 5–8 frames, including frames at interaction events, plus the
planner's acceptance criteria. It returns satisfied / not_satisfied / not_visually_verifiable
per criterion, plus an overall "depicts the prompt?" verdict.

**Two judge-prompt versions were used. The refinement was made after seeing verdicts, so
the second set is not a blind evaluation.**

| Scene | v1 prompt, single run (in each final run's report) | v2 prompt, overall "matches prompt", 3 repeats | v2 per-criterion stability |
|---|---|---|---|
| T1 | overall **false** (also false in the earlier pre-fix run) | 3/3 true | stable |
| T2 | overall **false**; "ball rolls ~3 m" not satisfied. An earlier v1 run on an identical-looking render said **true**. | 3/3 true | "kick contacts" 2/3 satisfied; "rolls ~3 m" 1/3 satisfied |
| T3 | true | 3/3 true | stable |
| T4 | overall false; all criteria "not verifiable" | 3/3 true | "spins continuously" 2/3 satisfied |

v1 → v2 change: judge the qualitative visual content, mention unmeasurable numeric details
instead of returning "not verifiable", and define overall as "does the animation depict the
prompt". Conclusion: the LLM judge is **noisy and prompt-sensitive**. Treat it as weak
evidence that complements the geometric checks, not as ground truth. A human rating study
is still needed (see the progress report).

## 4. Full Level 1 runs: stage timings

| Stage | T2 L1 run (s) | T4 L1 run (s) |
|---|---|---|
| Scene Planner | 17.0 | 16.4 |
| Asset Generation (1 new image) | 14.6 | 14.8 |
| Reconstruction (dataset version, push, queue, run, download, verify) | 157.1 (kernel 77.9) | 136.4 (kernel 89.3) |
| Layout + animation + audio | 0.09 | 0.09 |
| Blender build + render (144 frames, EEVEE) | 265.5 | 144.4 |
| Verification incl. judge | 14.8 | 16.4 |
| **Total** | **471.9** | **329.9** |

Both L1 runs **failed some checks** before fixes:
- T2: audio sync off by 98 ms, and the kick swung backwards.
- T4: `left_of` was violated, because `beside` was applied first, and the truck wobbled because of a residual tilt.

All of these were fixed and re-verified in the final runs (implementation.md §11).

Local render time varied between runs on the same laptop (58–250 s for 144 frames, about 0.4–1.7 s per frame), depending on concurrent load.

## 5. Kaggle jobs

| Job | Images | Result | Kernel time | Notes |
|---|---|---|---|---|
| `20261111-111240-15720c` | 4 | **failed** (2 submissions) | – | transformers 5.20 ViT key rename; strict load failed |
| `20261111-112042-91bdbf` | 4 | ✔ | 108 s | 0.82–0.84 s per image after warm-up (5.6 s first) |
| `20261111-113029-9a1d18` | 1 | ✔ | 78 s | robot (T2 L1) |
| `20261111-115336-e84309` | 1 | ✔ | 89 s | truck (T4 L1) |

| `20261111-124237-2cf168` | 2 | ✔ | – | barnhouse + car (T5 L1) |

| `20261111-152839-bb394c` (UniRig) | 1 mesh | ✔ | 185 s | 22 bones, skin 32,768 × 22 |
| `20261111-154023-83f306` (UniRig, via pipeline) | 1 mesh | ✔ | – | same result (fixed seed) |

GPU quota used today: 0.18 h (2.60 h → 2.78 h of 30 h, per `kaggle quota`).

## 6. Resources and cost

- OpenAI (est.): **$0.74** cumulative for 8 images (gpt-image-1-mini, medium) and 31 text calls (6 planning, 25 judge), against a cap of $2.00.
- TripoSR: 2.38 GB peak GPU memory on a 15 GB T4; inference under 1 s per image after warm-up. Model load (about 31 s) and Kaggle queueing dominate job time.
- Local: no CUDA; EEVEE on an Apple-silicon laptop.

## 7. Interpretation

- **Shown with measurements:**
  - prompt → valid scene graph;
  - real generated images → real TripoSR meshes from Kaggle;
  - meshes imported, levelled and placed so the requested relations hold on measured bounding boxes;
  - actions happen in the specified order (approach contact, causal kick → roll, bounces, 720° spin);
  - sound onsets measured in the final MP4 lie within 0–2 ms of the animation events;
  - valid MP4 and `.blend` for every run.
- **Semantic correctness** is supported by the geometric checks plus a noisy LLM judgement (§3). It has not been established by human evaluation.
- **Known quality limits:**
  - TripoSR shape error on the round table (T3): the top is skewed relative to the base. Its own multi-view renders show it, and so do our three-angle renders (`docs/evidence/views/round_table_*.png`). This is a reconstruction defect that rigid levelling cannot fix, and no current check detects it; the scene still passed all automated checks and the judge;
  - single-view reconstructions are lumpy for smooth primitives (the T1 ball);
  - the procedural rig is a bounding-box heuristic;
  - the small ball in T2 is hard to see at 640×480;
  - 4 prompts, 1 pipeline run each, so there is no statistical claim.
