# Evaluation report — `c22_clock_hands_half_turn`

- **Prompt:** A wooden chair stands beside a round table; the camera circles half way around them, travelling the same way a clock's hands go.
- **Output dir:** `/Users/kaungmyatkyaw/ISNA/outputs/20261211-172936_camagent_C22_clock_hands_half_turn`
- **Total wall time:** 4.3 s
- **Final MP4:** `None`
- **Blender project:** `/Users/kaungmyatkyaw/ISNA/outputs/20261211-172936_camagent_C22_clock_hands_half_turn/c22_clock_hands_half_turn.blend`
- **Estimated OpenAI spend (cumulative ledger):** $0.74

## Content guardrail

| Stage | Method | Result | Categories |
|---|---|---|---|
| scene_spec_text | local_screen | ok | - |

## Agents

| Agent | LLM? | Status | Time (s) | Fallbacks / errors |
|---|---|---|---|---|
| scene_planner | True | skipped | 0 | spec loaded from outputs/camera_agent_eval/20261211-172513/C22_clock_hands_half_turn/scene_spec_with_camera.json |
| asset_generation | False | success | 0.001 |  |
| reconstruction | False | success | 0.002 |  |
| scene_builder | False | success | 0.576 |  |
| animation | False | success | 0.003 |  |
| audio | False | success | 0.003 |  |
| scene_builder_render | False | success | 3.362 |  |
| verification | False | success | 0.001 |  |

## Asset provenance

| Object | Provenance | Level | Mesh |
|---|---|---|---|
| wooden_chair | triposr_kaggle_cached | L2_cached_reconstruction | `mesh.ply` |
| round_table | triposr_kaggle_cached | L2_cached_reconstruction | `mesh.ply` |

## Verification summary

| Group | Passed | Status |
|---|---|---|
| pipeline | 6/6 | pass |
| spec | 1/1 | pass |
| assets | 4/4 | pass |
| scene | 8/8 | pass |
| spatial | 1/1 | pass |
| temporal | 4/4 | pass |
| camera | 2/2 | pass |
| audio_sync | 0/0 | n/a |
| video | 0/1 | fail |
| semantic | 0/0 | n/a |

### pipeline

- **INFO** `agent:scene_planner` — skipped
- **PASS** `agent:asset_generation` — success
- **PASS** `agent:reconstruction` — success
- **PASS** `agent:scene_builder` — success
- **PASS** `agent:animation` — success
- **PASS** `agent:audio` — success
- **PASS** `agent:scene_builder_render` — success

### spec

- **PASS** `schema_valid` — 2 objects, 0 actions, 1 relations

### assets

- **PASS** `wooden_chair:image` — /Users/kaungmyatkyaw/ISNA/assets/images/wooden_chair_006914230d6c3f2a/raw.png
- **PASS** `wooden_chair:mesh` — triposr_kaggle_cached: /Users/kaungmyatkyaw/ISNA/assets/meshes/kaggle_jobs/20261111-112042-91bdbf/outputs/wooden_chair_006914230d6c3f2a/mesh.ply
- **PASS** `round_table:image` — /Users/kaungmyatkyaw/ISNA/assets/images/round_table_a8389ec386ca5cb8/raw.png
- **PASS** `round_table:mesh` — triposr_kaggle_cached: /Users/kaungmyatkyaw/ISNA/assets/meshes/kaggle_jobs/20261111-112042-91bdbf/outputs/round_table_a8389ec386ca5cb8/mesh.ply

### scene

- **PASS** `wooden_chair:imported` — source=mesh, faces=12000, vcol=Col
- **PASS** `wooden_chair:in_camera_view` — 100% of sampled vertices inside the frame at preview frame 72
- **PASS** `wooden_chair:visible_all_frames` — min visible fraction over sampled frames 100%
- **PASS** `wooden_chair:above_ground` — min z -0.000 m
- **PASS** `round_table:imported` — source=mesh, faces=12000, vcol=Col
- **PASS** `round_table:in_camera_view` — 100% of sampled vertices inside the frame at preview frame 72
- **PASS** `round_table:visible_all_frames` — min visible fraction over sampled frames 100%
- **PASS** `round_table:above_ground` — min z 0.000 m

### spatial

- **PASS** `wooden_chair beside round_table` — gap 0.20 m, |dy| 0.00, overlap=False (frame 1)

### temporal

- **PASS** `wooden_chair:keyframes` — 1008 keyframes
- **PASS** `round_table:keyframes` — 1008 keyframes
- **PASS** `wooden_chair:static_stays_static` — drift 0.0000 m
- **PASS** `round_table:static_stays_static` — drift 0.0000 m

### camera

- **PASS** `camera:orbit_sweep` — camera swept -180.0 deg around the scene vs planned -180.0 deg
- **PASS** `camera:orbit_radius_constant` — horizontal radius 3.52-3.52 m

### video

- **FAIL** `mp4_exists` — no MP4 produced

### semantic

- **INFO** `llm_judge` — semantic judge not enabled for this run; semantic correctness NOT established by file checks
