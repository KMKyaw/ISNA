# Evaluation report — `robot_kicks_ball`

- **Prompt:** A robot approaches a ball and kicks it.
- **Output dir:** `/Users/kaungmyatkyaw/ISNA/outputs/20261111-112950_t2_robot_kick_full`
- **Total wall time:** 471.9 s
- **Final MP4:** `/Users/kaungmyatkyaw/ISNA/outputs/20261111-112950_t2_robot_kick_full/final.mp4`
- **Blender project:** `/Users/kaungmyatkyaw/ISNA/outputs/20261111-112950_t2_robot_kick_full/robot_kicks_ball.blend`
- **Estimated OpenAI spend (cumulative ledger):** $0.175

## Agents

| Agent | LLM? | Status | Time (s) | Fallbacks / errors |
|---|---|---|---|---|
| scene_planner | True | success | 16.959 |  |
| asset_generation | False | success | 14.61 |  |
| reconstruction | False | success | 157.09 |  |
| scene_builder | False | success | 0.065 |  |
| animation | False | success | 0.007 |  |
| audio | False | success | 0.013 |  |
| scene_builder_render | False | success | 265.468 |  |
| verification | True | success | 14.755 |  |

## Asset provenance

| Object | Provenance | Level | Mesh |
|---|---|---|---|
| robot | triposr_kaggle | L1_full_pipeline | `mesh.ply` |
| ball | procedural_primitive | planner_requested_primitive | `-` |

## Timeline adjustments (Animation Agent)

- a1: kick lengthened 0.40s -> 0.60s (min readable kick duration)
- a2: start re-anchored from 2.40s to kick contact 2.50s

## Verification summary

| Group | Passed | Status |
|---|---|---|
| pipeline | 7/7 | pass |
| spec | 1/1 | pass |
| assets | 3/3 | pass |
| scene | 8/8 | pass |
| spatial | 1/1 | pass |
| temporal | 6/6 | pass |
| audio_sync | 0/1 | fail |
| video | 7/7 | pass |
| semantic | 2/5 | fail |

### pipeline

- **PASS** `agent:scene_planner` — success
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
- **PASS** `robot:mesh` — triposr_kaggle: /Users/kaungmyatkyaw/ISNA/assets/meshes/kaggle_jobs/20261111-113029-9a1d18/outputs/robot_1b8e48568efd4dc3/mesh.ply
- **PASS** `ball:primitive` — planner requested procedural primitive

### scene

- **PASS** `robot:imported` — source=mesh, faces=12000, vcol=Col
- **PASS** `robot:in_camera_view` — 100% of sampled vertices inside the frame at preview frame 61
- **PASS** `robot:visible_all_frames` — min visible fraction over sampled frames 100%
- **PASS** `robot:above_ground` — min z -0.010 m
- **PASS** `ball:imported` — source=primitive, faces=None, vcol=None
- **PASS** `ball:in_camera_view` — 100% of sampled vertices inside the frame at preview frame 61
- **PASS** `ball:visible_all_frames` — min visible fraction over sampled frames 100%
- **PASS** `ball:above_ground` — min z 0.000 m

### spatial

- **PASS** `robot left_of ball` — subj max-x -2.31 <= obj min-x -0.11 (frame 1)

### temporal

- **PASS** `robot:keyframes` — 1032 keyframes
- **PASS** `ball:keyframes` — 1008 keyframes
- **PASS** `a0:approach_reaches_target` — moved 2.17 m; end gap 0.05 m (start centre distance 2.62 m)
- **PASS** `a1:kick_animated` — kick keyframed frames 54-63; skeletal deformation 0.518 m
- **PASS** `a2:roll_displacement` — moved 3.00 m between frames 59-121
- **PASS** `ball:moves_only_after_contact` — motion before contact 0.000 m, after 3.00 m (contact frame 61)

### audio_sync

- **FAIL** `s0_impact:onset_vs_event` — expected 2.500s (anim event a1_contact frame 61), measured onset 2.402s, error 98.0 ms (tol 52 ms)
- **INFO** `detected_onsets` — [2.402]

### video

- **PASS** `video_stream` — h264 640x480
- **PASS** `frame_count` — 144 frames (expected 144)
- **PASS** `resolution` — 640x480
- **PASS** `frame_rate` — 24/1
- **PASS** `audio_stream` — aac
- **PASS** `av_duration_match` — video 6.000s audio 6.000s expected 6.000s
- **PASS** `frames_not_blank` — [{"t": 0.0, "ok": true, "std": 16.57, "mean": 171.65}, {"t": 3.0, "ok": true, "std": 16.58, "mean": 171.59}, {"t": 5.9, "ok": true, "std": 16.58, "mean": 171.59}]

### semantic

- **PASS** `llm_judge:Robot moves from its starting position and approaches until ` — Robot clearly moves from the left toward the ball over the frames and reaches the ball area by the 2.4s frame.
- **FAIL** `llm_judge:Robot performs a kick action that contacts the ball at time ` — No visible kicking pose or clear contact at the 2.4s frame; ball appears stationary at 2.4s and displacement is visible only in later frames.
- **FAIL** `llm_judge:An impact sound is played at 2.4s linked to the kick action.` — not visually verifiable
- **FAIL** `llm_judge:After contact (>=2.4s) the ball rolls away for ~3 meters and` — The ball moves rightward after contact but not clearly ~3 meters in the frames; rolling sound is not visually verifiable.
- **PASS** `llm_judge:Final positions: the ball ends up to the right_of the robot ` — In the final frames the ball is visibly to the right of the robot.
