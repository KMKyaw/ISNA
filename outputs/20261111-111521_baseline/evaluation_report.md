# Evaluation report — `baseline_ball_cube`

- **Prompt:** A red ball rolls toward a blue cube.
- **Output dir:** `/Users/kaungmyatkyaw/ISNA/outputs/20261111-111521_baseline`
- **Total wall time:** 70.6 s
- **Final MP4:** `/Users/kaungmyatkyaw/ISNA/outputs/20261111-111521_baseline/final.mp4`
- **Blender project:** `/Users/kaungmyatkyaw/ISNA/outputs/20261111-111521_baseline/baseline_ball_cube.blend`
- **Estimated OpenAI spend (cumulative ledger):** $0.12

## Agents

| Agent | LLM? | Status | Time (s) | Fallbacks / errors |
|---|---|---|---|---|
| scene_planner | True | skipped | 0 | spec loaded from scenes/baseline_ball_cube.json |
| asset_generation | False | success | 0.0 |  |
| scene_builder | False | success | 0.0 |  |
| animation | False | success | 0.002 |  |
| audio | False | success | 0.023 |  |
| scene_builder_render | False | success | 69.506 |  |
| verification | False | success | 0.444 |  |

## Asset provenance

| Object | Provenance | Level | Mesh |
|---|---|---|---|
| ball | procedural_primitive | planner_requested_primitive | `-` |
| cube | procedural_primitive | planner_requested_primitive | `-` |

## Verification summary

| Group | Passed | Status |
|---|---|---|
| pipeline | 5/6 | fail |
| spec | 1/1 | pass |
| assets | 2/2 | pass |
| scene | 8/8 | pass |
| spatial | 1/1 | pass |
| temporal | 4/4 | pass |
| audio_sync | 1/1 | pass |
| video | 7/7 | pass |
| semantic | 0/0 | n/a |

### pipeline

- **FAIL** `agent:scene_planner` — skipped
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

### audio_sync

- **PASS** `s0_thud:onset_vs_event` — expected 4.000s (anim event a0_ball_roll_arrival frame 97), measured onset 4.0s, error 0.0 ms (tol 52 ms)
- **INFO** `detected_onsets` — [4.0, 4.282, 4.408]

### video

- **PASS** `video_stream` — h264 640x480
- **PASS** `frame_count` — 120 frames (expected 120)
- **PASS** `resolution` — 640x480
- **PASS** `frame_rate` — 24/1
- **PASS** `audio_stream` — aac
- **PASS** `av_duration_match` — video 5.000s audio 5.000s expected 5.000s
- **PASS** `frames_not_blank` — [{"t": 0.0, "ok": true, "std": 15.02, "mean": 170.33}, {"t": 2.5, "ok": true, "std": 15.03, "mean": 170.22}, {"t": 4.9, "ok": true, "std": 15.24, "mean": 170.19}]

### semantic

- **INFO** `llm_judge` — semantic judge not enabled for this run; semantic correctness NOT established by file checks
