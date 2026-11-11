# Evaluation report — `red_ball_toward_blue_cube`

- **Prompt:** A red ball rolls toward a blue cube.
- **Output dir:** `/Users/kaungmyatkyaw/ISNA/outputs/20261111-114520_t1_ball_cube_final`
- **Total wall time:** 74.2 s
- **Final MP4:** `/Users/kaungmyatkyaw/ISNA/outputs/20261111-114520_t1_ball_cube_final/final.mp4`
- **Blender project:** `/Users/kaungmyatkyaw/ISNA/outputs/20261111-114520_t1_ball_cube_final/red_ball_toward_blue_cube.blend`
- **Estimated OpenAI spend (cumulative ledger):** $0.215

## Agents

| Agent | LLM? | Status | Time (s) | Fallbacks / errors |
|---|---|---|---|---|
| scene_planner | True | skipped | 0 | spec loaded from outputs/m2_planner/test1_spec.json |
| asset_generation | False | success | 0.0 |  |
| reconstruction | False | success | 0.001 |  |
| scene_builder | False | success | 0.137 |  |
| animation | False | success | 0.004 |  |
| audio | False | success | 0.007 |  |
| scene_builder_render | False | success | 62.967 |  |
| verification | True | success | 10.385 |  |

## Asset provenance

| Object | Provenance | Level | Mesh |
|---|---|---|---|
| red_ball | triposr_kaggle_cached | L2_cached_reconstruction | `mesh.ply` |
| blue_cube | procedural_primitive | planner_requested_primitive | `-` |

## Verification summary

| Group | Passed | Status |
|---|---|---|
| pipeline | 6/6 | pass |
| spec | 1/1 | pass |
| assets | 3/3 | pass |
| scene | 8/8 | pass |
| spatial | 1/1 | pass |
| temporal | 4/4 | pass |
| audio_sync | 1/1 | pass |
| video | 7/7 | pass |
| semantic | 2/3 | fail |

### pipeline

- **INFO** `agent:scene_planner` — skipped
- **PASS** `agent:asset_generation` — success
- **PASS** `agent:reconstruction` — success
- **PASS** `agent:scene_builder` — success
- **PASS** `agent:animation` — success
- **PASS** `agent:audio` — success
- **PASS** `agent:scene_builder_render` — success

### spec

- **PASS** `schema_valid` — 2 objects, 1 actions, 1 relations

### assets

- **PASS** `red_ball:image` — /Users/kaungmyatkyaw/ISNA/assets/images/red_ball_4e7623801d916bcd/raw.png
- **PASS** `red_ball:mesh` — triposr_kaggle_cached: /Users/kaungmyatkyaw/ISNA/assets/meshes/kaggle_jobs/20261111-112042-91bdbf/outputs/red_ball_4e7623801d916bcd/mesh.ply
- **PASS** `blue_cube:primitive` — planner requested procedural primitive

### scene

- **PASS** `red_ball:imported` — source=mesh, faces=12000, vcol=Col
- **PASS** `red_ball:in_camera_view` — 100% of sampled vertices inside the frame at preview frame 49
- **PASS** `red_ball:visible_all_frames` — min visible fraction over sampled frames 100%
- **PASS** `red_ball:above_ground` — min z -0.001 m
- **PASS** `blue_cube:imported` — source=primitive, faces=None, vcol=None
- **PASS** `blue_cube:in_camera_view` — 100% of sampled vertices inside the frame at preview frame 49
- **PASS** `blue_cube:visible_all_frames` — min visible fraction over sampled frames 100%
- **PASS** `blue_cube:above_ground` — min z 0.000 m

### spatial

- **PASS** `red_ball left_of blue_cube` — subj max-x -0.75 <= obj min-x -0.15 (frame 1)

### temporal

- **PASS** `red_ball:keyframes` — 1008 keyframes
- **PASS** `blue_cube:keyframes` — 1008 keyframes
- **PASS** `a0:roll_displacement` — moved 0.55 m between frames 1-49
- **PASS** `blue_cube:static_stays_static` — drift 0.0000 m

### audio_sync

- **PASS** `s1_impact:onset_vs_event` — expected 2.000s (anim event a0_arrival frame 49), measured onset 1.998s, error 2.0 ms (tol 52 ms)
- **INFO** `detected_onsets` — [1.998]

### video

- **PASS** `video_stream` — h264 640x480
- **PASS** `frame_count` — 144 frames (expected 144)
- **PASS** `resolution` — 640x480
- **PASS** `frame_rate` — 24/1
- **PASS** `audio_stream` — aac
- **PASS** `av_duration_match` — video 6.000s audio 6.000s expected 6.000s
- **PASS** `frames_not_blank` — [{"t": 0.0, "ok": true, "std": 25.34, "mean": 166.88}, {"t": 3.0, "ok": true, "std": 25.61, "mean": 167.02}, {"t": 5.9, "ok": true, "std": 25.6, "mean": 167.01}]

### semantic

- **PASS** `llm_judge:The red ball rolls from its starting position and reaches th` — [V.satisfied] Frames show the ball moving from left at t=0.0 to contact the cube by t=2.0, which is before 3s.
- **INFO** `llm_judge:A rolling sound plays while the ball moves.` — [V.not_visually_verifiable] Sound cannot be determined from image frames.
- **INFO** `llm_judge:An impact sound is heard at the moment the ball contacts the` — [V.not_visually_verifiable] Sound and its timing cannot be determined from images; visual contact occurs at t=2.0, not 1s.
- **PASS** `llm_judge:The blue cube is struck but remains visually in place (no se` — [V.satisfied] Frames show the ball contacting the cube and the cube remaining stationary with no visible separate action.
- **FAIL** `llm_judge:overall_matches_prompt` — frames at [0.0, 1.5, 2.0, 3.0, 4.5, 5.95]
