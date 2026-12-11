# Evaluation report — `robot_kick_backflip_orbit`

- **Prompt:** A robot kicks a ball, then does a celebratory backflip; the camera slowly circles around.
- **Output dir:** `/Users/kaungmyatkyaw/ISNA/outputs/20261211-171536_robot_backflip_orbit`
- **Total wall time:** 196.0 s
- **Final MP4:** `/Users/kaungmyatkyaw/ISNA/outputs/20261211-171536_robot_backflip_orbit/final.mp4`
- **Blender project:** `/Users/kaungmyatkyaw/ISNA/outputs/20261211-171536_robot_backflip_orbit/robot_kick_backflip_orbit.blend`
- **Estimated OpenAI spend (cumulative ledger):** $0.74

## Content guardrail

| Stage | Method | Result | Categories |
|---|---|---|---|
| scene_spec_text | local_screen | ok | - |

## Agents

| Agent | LLM? | Status | Time (s) | Fallbacks / errors |
|---|---|---|---|---|
| scene_planner | True | skipped | 0 | spec loaded from scenes/robot_backflip_orbit.json |
| asset_generation | False | success | 0.001 |  |
| reconstruction | False | success | 0.002 |  |
| scene_builder | False | success | 1.253 |  |
| motion_coder | True | success | 10.34 |  |
| animation | False | success | 0.007 |  |
| audio | False | success | 2.255 |  |
| scene_builder_render | False | success | 178.443 |  |
| verification | False | success | 0.879 |  |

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
| pipeline | 7/7 | pass |
| spec | 1/1 | pass |
| assets | 3/3 | pass |
| scene | 8/8 | pass |
| spatial | 1/1 | pass |
| temporal | 11/11 | pass |
| camera | 2/2 | pass |
| audio_sync | 6/6 | pass |
| video | 7/7 | pass |
| semantic | 0/0 | n/a |

### pipeline

- **INFO** `agent:scene_planner` — skipped
- **PASS** `agent:asset_generation` — success
- **PASS** `agent:reconstruction` — success
- **PASS** `agent:scene_builder` — success
- **PASS** `agent:motion_coder` — success
- **PASS** `agent:animation` — success
- **PASS** `agent:audio` — success
- **PASS** `agent:scene_builder_render` — success

### spec

- **PASS** `schema_valid` — 2 objects, 4 actions, 1 relations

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

- **PASS** `robot:keyframes` — 1276 keyframes
- **PASS** `ball:keyframes` — 1260 keyframes
- **PASS** `a0:approach_reaches_target` — moved 2.17 m; end gap 0.10 m (start centre distance 2.62 m)
- **PASS** `a1:kick_animated` — kick keyframed frames 54-63; unirig_learned rig, skeletal deformation 0.494 m
- **PASS** `a1:kicking_foot_moves_forward` — unirig_learned: kicking-leg vertices move 0.270 m forward (local -Y) from wind-up start to contact
- **PASS** `a2:roll_displacement` — moved 3.00 m between frames 59-121
- **PASS** `a0:faces_travel_direction` — median heading error 0.0 deg over 8 moving samples
- **PASS** `ball:moves_only_after_contact` — motion before contact 0.000 m, after 3.00 m (contact frame 61)
- **PASS** `a3:custom_motion_generated` — 1 attempt(s); sandbox validation passed: static check + sandbox + output limits
- **PASS** `a3:custom_motion_rendered` — Blender root position vs validated samples: max error 0.1 mm over 9 sampled frames
- **PASS** `a3:custom_motion_nontrivial` — path 0.00 m, max lift 0.80 m, turn 0 deg

### camera

- **PASS** `camera:orbit_sweep` — camera swept 60.0 deg around the scene vs planned 60.0 deg
- **PASS** `camera:orbit_radius_constant` — horizontal radius 9.51-9.55 m

### audio_sync

- **PASS** `s0_impact:onset_vs_event` — expected 2.500s (anim event a1_contact frame 61), measured onset 2.5s, error 0.0 ms (tol 52 ms)
- **PASS** `s2_land:onset_vs_event` — expected 6.513s (anim event a3_landing1 frame 157), measured onset 6.514s, error 0.7 ms (tol 52 ms)
- **INFO** `detected_onsets` — [0.37, 0.376, 0.496, 0.726, 0.846, 1.132, 2.5, 3.488, 3.496, 3.504, 6.514]
- **PASS** `music_bed_present` — playful bed at 104 bpm: stem RMS 0.057; its gain in the decoded MP4 mix is 0.96 (expected 1.0)
- **PASS** `music_ducked_under_dialogue` — music level during speech vs just before: 0.35
- **PASS** `dialogue_0:speech_present` — “Watch this kick!” by robot at 0.30s for 0.93s: RMS 0.081 vs 0.000 in the 0.25 s before (TTS: macOS say)
- **PASS** `dialogue_1:speech_present` — “Goal!” by robot at 3.40s for 0.43s: RMS 0.072 vs 0.062 in the 0.25 s before (TTS: macOS say)

### video

- **PASS** `video_stream` — h264 640x480
- **PASS** `frame_count` — 180 frames (expected 180)
- **PASS** `resolution` — 640x480
- **PASS** `frame_rate` — 24/1
- **PASS** `audio_stream` — aac
- **PASS** `av_duration_match` — video 7.500s audio 7.500s expected 7.500s
- **PASS** `frames_not_blank` — [{"t": 0.0, "ok": true, "std": 16.16, "mean": 171.99}, {"t": 3.75, "ok": true, "std": 14.9, "mean": 170.77}, {"t": 7.4, "ok": true, "std": 13.64, "mean": 168.7}]

### semantic

- **INFO** `llm_judge` — semantic judge not enabled for this run; semantic correctness NOT established by file checks
