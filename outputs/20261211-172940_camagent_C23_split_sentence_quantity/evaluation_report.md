# Evaluation report — `c23_split_sentence_quantity`

- **Prompt:** The robot walks up to the ball. The camera starts circling counter-clockwise as it walks. The robot kicks the ball. By the time the ball stops rolling, the camera has gone half way around.
- **Output dir:** `/Users/kaungmyatkyaw/ISNA/outputs/20261211-172940_camagent_C23_split_sentence_quantity`
- **Total wall time:** 5.6 s
- **Final MP4:** `None`
- **Blender project:** `/Users/kaungmyatkyaw/ISNA/outputs/20261211-172940_camagent_C23_split_sentence_quantity/c23_split_sentence_quantity.blend`
- **Estimated OpenAI spend (cumulative ledger):** $0.74

## Content guardrail

| Stage | Method | Result | Categories |
|---|---|---|---|
| scene_spec_text | local_screen | ok | - |

## Agents

| Agent | LLM? | Status | Time (s) | Fallbacks / errors |
|---|---|---|---|---|
| scene_planner | True | skipped | 0 | spec loaded from outputs/camera_agent_eval/20261211-172513/C23_split_sentence_quantity/scene_spec_with_camera.json |
| asset_generation | False | success | 0.001 |  |
| reconstruction | False | success | 0.001 |  |
| scene_builder | False | success | 0.465 |  |
| animation | False | success | 0.004 |  |
| audio | False | success | 1.725 |  |
| scene_builder_render | False | success | 3.092 |  |
| verification | False | success | 0.001 |  |

## Asset provenance

| Object | Provenance | Level | Mesh |
|---|---|---|---|
| robot | triposr_kaggle_cached | L2_cached_reconstruction | `mesh.ply` |
| ball | procedural_primitive | planner_requested_primitive | `-` |

## Timeline adjustments (Animation Agent)

- a1: kick lengthened 0.40s -> 0.60s (min readable kick duration)
- a2: start re-anchored from 2.40s to kick contact 2.50s

## Verification summary

| Group | Passed | Status |
|---|---|---|
| pipeline | 6/6 | pass |
| spec | 1/1 | pass |
| assets | 3/3 | pass |
| scene | 8/8 | pass |
| spatial | 1/1 | pass |
| temporal | 8/8 | pass |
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

- **PASS** `schema_valid` — 2 objects, 3 actions, 1 relations

### assets

- **PASS** `robot:image` — /Users/kaungmyatkyaw/ISNA/assets/images/robot_1b8e48568efd4dc3/raw.png
- **PASS** `robot:mesh` — triposr_kaggle_cached: /Users/kaungmyatkyaw/ISNA/assets/meshes/kaggle_jobs/20261111-113029-9a1d18/outputs/robot_1b8e48568efd4dc3/mesh.ply
- **PASS** `ball:primitive` — planner requested procedural primitive

### scene

- **PASS** `robot:imported` — source=mesh, faces=12000, vcol=Col
- **PASS** `robot:in_camera_view` — 100% of sampled vertices inside the frame at preview frame 61
- **PASS** `robot:visible_all_frames` — min visible fraction over sampled frames 100%
- **PASS** `robot:above_ground` — min z -0.019 m
- **PASS** `ball:imported` — source=primitive, faces=None, vcol=None
- **PASS** `ball:in_camera_view` — 100% of sampled vertices inside the frame at preview frame 61
- **PASS** `ball:visible_all_frames` — min visible fraction over sampled frames 100%
- **PASS** `ball:above_ground` — min z 0.000 m

### spatial

- **PASS** `robot left_of ball` — subj max-x -2.31 <= obj min-x -0.11 (frame 1)

### temporal

- **PASS** `robot:keyframes` — 1024 keyframes
- **PASS** `ball:keyframes` — 1008 keyframes
- **PASS** `a0:approach_reaches_target` — moved 2.17 m; end gap 0.10 m (start centre distance 2.62 m)
- **PASS** `a1:kick_animated` — kick keyframed frames 54-63; unirig_learned rig, skeletal deformation 0.494 m
- **PASS** `a1:kicking_foot_moves_forward` — unirig_learned: kicking-leg vertices move 0.270 m forward (local -Y) from wind-up start to contact
- **PASS** `a2:roll_displacement` — moved 3.00 m between frames 59-121
- **PASS** `a0:faces_travel_direction` — median heading error 0.0 deg over 8 moving samples
- **PASS** `ball:moves_only_after_contact` — motion before contact 0.000 m, after 3.00 m (contact frame 61)

### camera

- **PASS** `camera:orbit_sweep` — camera swept 180.0 deg around the scene vs planned 180.0 deg
- **PASS** `camera:orbit_radius_constant` — horizontal radius 5.00-5.09 m

### video

- **FAIL** `mp4_exists` — no MP4 produced

### semantic

- **INFO** `llm_judge` — semantic judge not enabled for this run; semantic correctness NOT established by file checks
