# Evaluation (measured on 2026-11-11)

All numbers come from saved artifacts: `outputs/*/run_summary.json`, `evaluation_report.md`,
`assets/meshes/kaggle_jobs/*_result.json` and `outputs/billing_ledger.json`. Copies of
the key files are in `docs/evidence/runs/`. Nothing below is estimated, except the
OpenAI cost, which is the budget gate's own conservative per-call estimate (marked *est.*).

## 1. Runs

| Run | What it demonstrates | Fallback level |
|---|---|---|
| `20261111-112950_t2_robot_kick_full` | **Complete Level 1 pipeline from the prompt**: new plan → new image → new Kaggle TripoSR job → Blender → audio → MP4 → verification | L1 (robot) |
| `20261111-114635_t2_robot_kick_final` | Same scene spec re-rendered after the defect fixes (§4) | L2 cached reconstruction |
| `20261111-114520_t1_ball_cube_final` | Test 1 from its planner spec (planned in the M2 run, image in M3, mesh from Kaggle job `…91bdbf`) | L2 cached reconstruction |
| `20261111-114756_t3_chair_table_final` | Test 3 from its planner spec, two reconstructed meshes | L2 cached reconstruction |
| `…_baseline` (M1) | Primitive-only renderer baseline | L4 by design |

"L2 cached" means the mesh is a real TripoSR reconstruction made earlier today for the
identical input image (SHA-256 match). It was not re-run on Kaggle, to save GPU quota.

## 2. Per-test results

| Metric | Test 1: red ball → blue cube | Test 2: robot approaches & kicks ball | Test 3: chair beside table |
|---|---|---|---|
| Planning (gpt-5-mini, Structured Outputs) | success, 1 attempt, 16.4 s | success, 1 attempt, 18.1 s (M2) / 17.0 s (full run) | success, 1 attempt, 7.8 s |
| Objects / asset types chosen by planner | ball = generated_3d, cube = primitive | robot = generated_3d + `rigging`, ball = primitive | chair, table = generated_3d |
| Image generation (gpt-image-1-mini, medium, transparent) | success, 15.7 s | success, 13.6 s (M3) / 14.6 s (full run) | success, 14.4 s + 12.2 s |
| Reconstruction (TripoSR, Kaggle T4) | success (job 91bdbf) | success (job 9a1d18, full run) | success, 2 meshes (job 91bdbf) |
| Mesh faces raw → decimated | 116,872 → 12,000 | 71,368 → 12,000 | 49,332 / 60,436 → 12,000 each |
| Mesh import into Blender | pass (vertex colours) | pass (vertex colours, procedural rig) | pass ×2 |
| Spatial relation (measured, frame 1) | `left_of` pass | `left_of` pass | `beside` pass |
| Animation checks | roll displacement pass | approach reaches target (end gap 0.05 m) pass; ball static before contact (0.000 m), moves 3.00 m after, pass; skeletal deformation 0.518 m | static objects stay static (drift 0.0000 m) pass |
| Audio sync (onset measured from MP4 vs animation event) | impact anchored from planner 1.0 s → contact 2.0 s; error **2.0 ms** | impact at kick contact 2.5 s; error **0.0 ms** | n/a (no sound events planned) |
| Video | H.264 640×480, 24 fps, 144 frames, A/V 6.000 s | same | same |
| LLM semantic judge (gpt-5-mini, frames only) | 2 satisfied, 2 not verifiable (audio), **overall: does not match** | 4 satisfied, 2 not verifiable, **overall: matches** | 3 satisfied, **overall: matches** |
| Wall time of final render run | 74.2 s (render 58 s) | 81.3 s (render 59 s); full L1 run 471.9 s | 155.0 s (render 138 s) |
| Peak GPU memory (TripoSR) | 2,379.5 MB | 2,379.5 MB | 2,379.5 MB |
| Errors / fallbacks | none in final run; L2 cache | none in final run; L2 cache | none in final run; L2 cache |

Verification groups in the final runs (passed/total):

| Group | Test 1 | Test 2 | Test 3 |
|---|---|---|---|
| pipeline | 6/6 | 6/6 | 6/6 |
| spec | 1/1 | 1/1 | 1/1 |
| assets | 3/3 | 3/3 | 4/4 |
| scene (imported, in view, above ground) | 8/8 | 8/8 | 8/8 |
| spatial | 1/1 | 1/1 | 1/1 |
| temporal | 4/4 | 6/6 | 4/4 |
| audio_sync | 1/1 | 1/1 | n/a |
| video | 7/7 | 7/7 | 7/7 |
| semantic (LLM judge) | **2/3 fail** | 4/4 | 4/4 |

### Full Level 1 run (Test 2, from the prompt), stage timings

| Stage | Time (s) |
|---|---|
| Scene Planner (1,570 in / 1,255 out tokens) | 17.0 |
| Asset Generation (1 new image) | 14.6 |
| Reconstruction: dataset version + kernel push + queue + run + download + verify | 157.1 (kernel itself 77.9; model load 30.9; inference 4.1; marching cubes 2.4) |
| Layout + animation + audio | 0.09 |
| Blender build + render (144 frames EEVEE; ran concurrently with another render) | 265.5 |
| Verification (incl. LLM judge) | 14.8 |
| **Total** | **471.9** |

This first L1 run **failed two verification groups**: audio sync (98 ms error) and the
semantic judge. It also showed the kick swinging backwards. These are defects 5, 6 and 8
in implementation.md §11. The final Test 2 run is the same spec after those fixes.

## 3. Kaggle reconstruction jobs

| Job | Images | Result | Notes |
|---|---|---|---|
| `20261111-111240-15720c` | 4 | **failed** (2 submissions) | transformers 5.20 renamed ViT keys; strict load failed. Diagnosed from the job report. |
| `20261111-112042-91bdbf` | 4 | success, 195 s total, kernel 108 s | first inference 5.6 s (warm-up), then 0.82–0.84 s per image; 2.38 GB peak |
| `20261111-113029-9a1d18` | 1 | success, 150 s total, kernel 78 s | inference 4.1 s (single image includes warm-up) |

GPU quota used: about 0.1 h in total. Quota before the work: 27.4 h of 30 h remaining.

## 4. Resource and cost summary

- **OpenAI** (budget-gate estimate, conservative): $0.255 cumulative for 5 images and 9 text calls (4 planning + 5 semantic-judge). The cap was $2.00.
- **Kaggle GPU**: T4; 2.38 GB peak memory, about 15 % of the T4's 15 GB.
- **Local**: Apple-silicon laptop, no CUDA. EEVEE renders 144 frames at 640×480 in 58–138 s (about 0.4–1.0 s per frame).

## 5. Interpretation (what the evidence does and does not show)

- **Shown:** prompt → validated scene graph → real generated images → real TripoSR meshes from Kaggle → automatic layout satisfying the requested relation → animation in the specified order → a sound whose measured onset matches the animation contact frame within 2 ms → valid MP4 and `.blend`.
- **Semantic correctness** comes from two separate sources: geometric checks (relations, approach contact, causal motion), and a *model* judgement on sampled frames. The judge is a single LLM opinion, not a human study.
- **Test 1 is a partial failure.** TripoSR's single-view reconstruction of a smooth sphere is lumpy, with a hallucinated back side (mesh proportions 0.99 × 0.74 × 1.0). The planned roll distance was only about 0.6 m, and the judge did not accept the result as a ball rolling. A planner choice of `primitive` for simple geometric shapes, or a sphericity check that falls back to a primitive, would likely fix it. Neither is implemented.
- **Rigging** is a heuristic 3-bone procedural rig. It produces measurable skeletal deformation in the right direction, but it is not a learned rig and was not evaluated for visual plausibility beyond inspection and the judge.
- **Evaluation set** is 3 prompts, one run each, so there is no statistical claim.
