# Evaluation report — `c04_request_rise`

- **Prompt:** A red ball rolls toward a blue cube; the camera rises up high to reveal the whole scene.
- **Output dir:** `/Users/kaungmyatkyaw/ISNA/outputs/20261211-164642_camagent_C04_request_rise`
- **Total wall time:** 5.3 s
- **Final MP4:** `None`
- **Blender project:** `/Users/kaungmyatkyaw/ISNA/outputs/20261211-164642_camagent_C04_request_rise/c04_request_rise.blend`
- **Estimated OpenAI spend (cumulative ledger):** $0.74

## Content guardrail

| Stage | Method | Result | Categories |
|---|---|---|---|
| scene_spec_text | local_screen | ok | - |

## Agents

| Agent | LLM? | Status | Time (s) | Fallbacks / errors |
|---|---|---|---|---|
| scene_planner | True | skipped | 0 | spec loaded from outputs/camera_agent_eval/20261211-164456/C04_request_rise/scene_spec_with_camera.json |
| asset_generation | False | success | 0.001 |  |
| scene_builder | False | success | 0.0 |  |
| animation | False | success | 0.006 |  |
| audio | False | success | 0.006 |  |
| scene_builder_render | False | success | 4.905 |  |
| verification | False | success | 0.054 |  |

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
| camera | 1/1 | pass |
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

- **PASS** `camera:crane_rises` — elevation 6.0 deg -> 55.0 deg; height 0.96 -> 4.82 m

### video

- **FAIL** `mp4_exists` — no MP4 produced

### semantic

- **INFO** `llm_judge` — semantic judge not enabled for this run; semantic correctness NOT established by file checks
