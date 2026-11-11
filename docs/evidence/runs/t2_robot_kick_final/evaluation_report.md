# Evaluation report — `robot_kicks_ball`

- **Prompt:** A robot approaches a ball and kicks it.
- **Output dir:** `/Users/kaungmyatkyaw/ISNA/outputs/20261111-120923_t2_robot_kick_final`
- **Total wall time:** 244.8 s
- **Final MP4:** `/Users/kaungmyatkyaw/ISNA/outputs/20261111-120923_t2_robot_kick_final/final.mp4`
- **Blender project:** `/Users/kaungmyatkyaw/ISNA/outputs/20261111-120923_t2_robot_kick_final/robot_kicks_ball.blend`
- **Estimated OpenAI spend (cumulative ledger):** $0.37

## Agents

| Agent | LLM? | Status | Time (s) | Fallbacks / errors |
|---|---|---|---|---|
| scene_planner | True | skipped | 0 | spec loaded from outputs/20261111-112950_t2_robot_kick_full/scene_spec.json |
| asset_generation | False | success | 0.001 |  |
| reconstruction | False | success | 0.002 |  |
| scene_builder | False | success | 1.433 |  |
| animation | False | success | 0.004 |  |
| audio | False | success | 0.006 |  |
| scene_builder_render | False | success | 227.264 |  |
| verification | True | success | 14.752 |  |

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
| temporal | 6/6 | pass |
| audio_sync | 1/1 | pass |
| video | 7/7 | pass |
| semantic | 3/5 | fail |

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

- **PASS** `robot:keyframes` — 1032 keyframes
- **PASS** `ball:keyframes` — 1008 keyframes
- **PASS** `a0:approach_reaches_target` — moved 2.17 m; end gap 0.10 m (start centre distance 2.62 m)
- **PASS** `a1:kick_animated` — kick keyframed frames 54-63; skeletal deformation 0.5194 m
- **PASS** `a2:roll_displacement` — moved 3.00 m between frames 59-121
- **PASS** `ball:moves_only_after_contact` — motion before contact 0.000 m, after 3.00 m (contact frame 61)

### audio_sync

- **PASS** `s0_impact:onset_vs_event` — expected 2.500s (anim event a1_contact frame 61), measured onset 2.5s, error 0.0 ms (tol 52 ms)
- **INFO** `detected_onsets` — [2.5]

### video

- **PASS** `video_stream` — h264 640x480
- **PASS** `frame_count` — 144 frames (expected 144)
- **PASS** `resolution` — 640x480
- **PASS** `frame_rate` — 24/1
- **PASS** `audio_stream` — aac
- **PASS** `av_duration_match` — video 6.000s audio 6.000s expected 6.000s
- **PASS** `frames_not_blank` — [{"t": 0.0, "ok": true, "std": 16.57, "mean": 170.84}, {"t": 3.0, "ok": true, "std": 16.75, "mean": 171.38}, {"t": 5.9, "ok": true, "std": 16.34, "mean": 171.34}]

### semantic

- **PASS** `llm_judge:Robot moves from its starting position and approaches until ` — [satisfied] Frames show the robot moving from its initial pose (t=0.0) toward the ball and contacting it by the frame at t=2.5 s (third frame).
- **PASS** `llm_judge:Robot performs a kick action that contacts the ball at time ` — [satisfied] The contact event is visible at the frame corresponding to t=2.5 s. The animation engine may shift times by ±0.3 s, so a 2.5 s contact is consistent with a 2.4 s midpoint.
- **INFO** `llm_judge:An impact sound is played at 2.4s linked to the kick action.` — [not_visually_verifiable] Presence or timing of sound cannot be determined from image frames alone.
- **FAIL** `llm_judge:After contact (>=2.4s) the ball rolls away for ~3 meters and` — [not_satisfied] The ball is seen moving away after contact, but the displacement visible across frames is modest and does not appear to be ~3 meters. Additionally, rolling sound cannot be verified from images.
- **PASS** `llm_judge:Final positions: the ball ends up to the right_of the robot ` — [satisfied] In the final frames the ball is positioned to the right of the robot from the camera viewpoint.
- **FAIL** `llm_judge:overall_matches_prompt` — frames at [0.0, 1.5, 2.5, 3.0, 4.5, 5.95]
