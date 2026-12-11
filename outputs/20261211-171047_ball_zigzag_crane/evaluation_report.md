# Evaluation report — `ball_zigzag_crane`

- **Prompt:** A red ball hops in a zig-zag towards a blue cube while the camera cranes up.
- **Output dir:** `/Users/kaungmyatkyaw/ISNA/outputs/20261211-171047_ball_zigzag_crane`
- **Total wall time:** 179.1 s
- **Final MP4:** `/Users/kaungmyatkyaw/ISNA/outputs/20261211-171047_ball_zigzag_crane/final.mp4`
- **Blender project:** `/Users/kaungmyatkyaw/ISNA/outputs/20261211-171047_ball_zigzag_crane/ball_zigzag_crane.blend`
- **Estimated OpenAI spend (cumulative ledger):** $0.74

## Content guardrail

| Stage | Method | Result | Categories |
|---|---|---|---|
| scene_spec_text | local_screen | ok | - |

## Agents

| Agent | LLM? | Status | Time (s) | Fallbacks / errors |
|---|---|---|---|---|
| scene_planner | True | skipped | 0 | spec loaded from scenes/ball_zigzag_crane.json |
| asset_generation | False | success | 0.001 |  |
| scene_builder | False | success | 0.0 |  |
| motion_coder | True | success | 18.126 |  |
| animation | False | success | 0.003 |  |
| audio | False | success | 0.025 |  |
| scene_builder_render | False | success | 157.968 |  |
| verification | False | success | 1.051 |  |

## Asset provenance

| Object | Provenance | Level | Mesh |
|---|---|---|---|
| ball | procedural_primitive | planner_requested_primitive | `-` |
| cube | procedural_primitive | planner_requested_primitive | `-` |

## Verification summary

| Group | Passed | Status |
|---|---|---|
| pipeline | 6/6 | pass |
| spec | 1/1 | pass |
| assets | 2/2 | pass |
| scene | 8/8 | pass |
| spatial | 1/1 | pass |
| temporal | 6/6 | pass |
| camera | 1/1 | pass |
| audio_sync | 3/3 | pass |
| video | 7/7 | pass |
| semantic | 0/0 | n/a |

### pipeline

- **INFO** `agent:scene_planner` — skipped
- **PASS** `agent:asset_generation` — success
- **PASS** `agent:scene_builder` — success
- **PASS** `agent:motion_coder` — success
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
- **PASS** `ball:in_camera_view` — 100% of sampled vertices inside the frame at preview frame 41
- **PASS** `ball:visible_all_frames` — min visible fraction over sampled frames 100%
- **PASS** `ball:above_ground` — min z 0.000 m
- **PASS** `cube:imported` — source=primitive, faces=None, vcol=None
- **PASS** `cube:in_camera_view` — 100% of sampled vertices inside the frame at preview frame 41
- **PASS** `cube:visible_all_frames` — min visible fraction over sampled frames 100%
- **PASS** `cube:above_ground` — min z 0.000 m

### spatial

- **PASS** `ball left_of cube` — subj max-x -3.40 <= obj min-x -0.40 (frame 1)

### temporal

- **PASS** `ball:keyframes` — 840 keyframes
- **PASS** `cube:keyframes` — 840 keyframes
- **PASS** `cube:static_stays_static` — drift 0.0000 m
- **PASS** `a0:custom_motion_generated` — 2 attempt(s); sandbox validation passed: static check + sandbox + output limits
- **PASS** `a0:custom_motion_rendered` — Blender root position vs validated samples: max error 0.1 mm over 17 sampled frames
- **PASS** `a0:custom_motion_nontrivial` — path 3.02 m, max lift 0.40 m, turn 0 deg

### camera

- **PASS** `camera:crane_rises` — elevation 6.0 deg -> 55.0 deg; height 1.22 -> 5.75 m

### audio_sync

- **PASS** `s0_bounce:onset_vs_event` — expected 1.667s (anim event a0_landing1 frame 41), measured onset 1.666s, error 0.7 ms (tol 52 ms)
- **PASS** `derived_a0_landing2:onset_vs_event` — expected 2.833s (anim event a0_landing2 frame 69), measured onset 2.832s, error 1.3 ms (tol 52 ms)
- **PASS** `derived_a0_landing3:onset_vs_event` — expected 4.000s (anim event a0_landing3 frame 97), measured onset 4.0s, error 0.0 ms (tol 52 ms)
- **INFO** `detected_onsets` — [1.666, 2.832, 4.0]

### video

- **PASS** `video_stream` — h264 640x480
- **PASS** `frame_count` — 120 frames (expected 120)
- **PASS** `resolution` — 640x480
- **PASS** `frame_rate` — 24/1
- **PASS** `audio_stream` — aac
- **PASS** `av_duration_match` — video 5.000s audio 5.000s expected 5.000s
- **PASS** `frames_not_blank` — [{"t": 0.0, "ok": true, "std": 18.53, "mean": 168.22}, {"t": 2.5, "ok": true, "std": 13.95, "mean": 172.31}, {"t": 4.9, "ok": true, "std": 10.46, "mean": 176.16}]

### semantic

- **INFO** `llm_judge` — semantic judge not enabled for this run; semantic correctness NOT established by file checks
