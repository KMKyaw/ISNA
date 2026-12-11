# Evaluation report — `c14_clockwise_orbit`

- **Prompt:** A red ball rolls toward a blue cube while the camera circles a quarter turn clockwise.
- **Output dir:** `/Users/kaungmyatkyaw/ISNA/outputs/20261211-172856_camagent_C14_clockwise_orbit`
- **Total wall time:** 3.6 s
- **Final MP4:** `None`
- **Blender project:** `/Users/kaungmyatkyaw/ISNA/outputs/20261211-172856_camagent_C14_clockwise_orbit/c14_clockwise_orbit.blend`
- **Estimated OpenAI spend (cumulative ledger):** $0.74

## Content guardrail

| Stage | Method | Result | Categories |
|---|---|---|---|
| scene_spec_text | local_screen | ok | - |

## Agents

| Agent | LLM? | Status | Time (s) | Fallbacks / errors |
|---|---|---|---|---|
| scene_planner | True | skipped | 0 | spec loaded from outputs/camera_agent_eval/20261211-172513/C14_clockwise_orbit/scene_spec_with_camera.json |
| asset_generation | False | success | 0.001 |  |
| scene_builder | False | success | 0.0 |  |
| animation | False | success | 0.006 |  |
| audio | False | success | 0.003 |  |
| scene_builder_render | False | success | 3.245 |  |
| verification | False | success | 0.001 |  |

## Asset provenance

| Object | Provenance | Level | Mesh |
|---|---|---|---|
| ball | procedural_primitive | planner_requested_primitive | `-` |
| cube | procedural_primitive | planner_requested_primitive | `-` |

## Verification summary

| Group | Passed | Status |
|---|---|---|
| pipeline | 5/5 | pass |
| spec | 1/1 | pass |
| assets | 2/2 | pass |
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
- **PASS** `agent:scene_builder` — success
- **PASS** `agent:animation` — success
- **PASS** `agent:audio` — success
- **PASS** `agent:scene_builder_render` — success

### spec

- **PASS** `schema_valid` — 2 objects, 1 actions, 1 relations

### assets

- **PASS** `ball:primitive` — planner requested procedural primitive
- **PASS** `cube:primitive` — planner requested procedural primitive

### scene

- **PASS** `ball:imported` — source=primitive, faces=None, vcol=None
- **PASS** `ball:in_camera_view` — 100% of sampled vertices inside the frame at preview frame 97
- **PASS** `ball:visible_all_frames` — min visible fraction over sampled frames 100%
- **PASS** `ball:above_ground` — min z 0.000 m
- **PASS** `cube:imported` — source=primitive, faces=None, vcol=None
- **PASS** `cube:in_camera_view` — 100% of sampled vertices inside the frame at preview frame 97
- **PASS** `cube:visible_all_frames` — min visible fraction over sampled frames 100%
- **PASS** `cube:above_ground` — min z 0.000 m

### spatial

- **PASS** `ball left_of cube` — subj max-x -2.90 <= obj min-x -0.40 (frame 1)

### temporal

- **PASS** `ball:keyframes` — 840 keyframes
- **PASS** `cube:keyframes` — 840 keyframes
- **PASS** `a0_ball_roll:roll_displacement` — moved 2.45 m between frames 13-97
- **PASS** `cube:static_stays_static` — drift 0.0000 m

### camera

- **PASS** `camera:orbit_sweep` — camera swept -90.0 deg around the scene vs planned -90.0 deg
- **PASS** `camera:orbit_radius_constant` — horizontal radius 5.00-5.02 m

### video

- **FAIL** `mp4_exists` — no MP4 produced

### semantic

- **INFO** `llm_judge` — semantic judge not enabled for this run; semantic correctness NOT established by file checks
