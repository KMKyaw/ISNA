# Evaluation report — `robot_kick_unirig`

- **Prompt:** A robot approaches a ball and kicks it.
- **Output dir:** `/Users/kaungmyatkyaw/ISNA/outputs/20261111-154019_t10_unirig_pipeline`
- **Total wall time:** 370.5 s
- **Final MP4:** `/Users/kaungmyatkyaw/ISNA/outputs/20261111-154019_t10_unirig_pipeline/final.mp4`
- **Blender project:** `/Users/kaungmyatkyaw/ISNA/outputs/20261111-154019_t10_unirig_pipeline/robot_kick_unirig.blend`
- **Estimated OpenAI spend (cumulative ledger):** $0.74

## Content guardrail

| Stage | Method | Result | Categories |
|---|---|---|---|
| scene_spec_text | openai_moderation | ok | - |

## Agents

| Agent | LLM? | Status | Time (s) | Fallbacks / errors |
|---|---|---|---|---|
| scene_planner | True | skipped | 0 | spec loaded from scenes/robot_kick_unirig.json |
| asset_generation | False | success | 0.001 |  |
| reconstruction | False | success | 256.18 |  |
| scene_builder | False | success | 0.456 |  |
| animation | False | success | 0.004 |  |
| audio | False | success | 4.467 |  |
| scene_builder_render | False | success | 106.351 |  |
| verification | False | success | 0.675 |  |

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
| audio_sync | 5/5 | pass |
| video | 7/7 | pass |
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

### audio_sync

- **PASS** `s0_impact:onset_vs_event` — expected 2.500s (anim event a1_contact frame 61), measured onset 2.5s, error 0.0 ms (tol 52 ms)
- **INFO** `detected_onsets` — [0.364, 0.37, 0.376, 0.496, 0.726, 0.846, 1.132, 2.5, 3.688, 3.696, 3.704]
- **PASS** `music_bed_present` — playful bed at 104 bpm: stem RMS 0.053; its gain in the decoded MP4 mix is 0.97 (expected 1.0)
- **PASS** `music_ducked_under_dialogue` — music level during speech vs just before: 0.31
- **PASS** `dialogue_0:speech_present` — “Watch this kick!” by robot at 0.30s for 0.93s: RMS 0.081 vs 0.000 in the 0.25 s before (TTS: macOS say)
- **PASS** `dialogue_1:speech_present` — “Goal!” by robot at 3.60s for 0.43s: RMS 0.072 vs 0.000 in the 0.25 s before (TTS: macOS say)

### video

- **PASS** `video_stream` — h264 640x480
- **PASS** `frame_count` — 144 frames (expected 144)
- **PASS** `resolution` — 640x480
- **PASS** `frame_rate` — 24/1
- **PASS** `audio_stream` — aac
- **PASS** `av_duration_match` — video 6.000s audio 6.000s expected 6.000s
- **PASS** `frames_not_blank` — [{"t": 0.0, "ok": true, "std": 16.22, "mean": 171.16}, {"t": 3.0, "ok": true, "std": 16.39, "mean": 171.7}, {"t": 5.9, "ok": true, "std": 15.98, "mean": 171.67}]

### semantic

- **INFO** `llm_judge` — semantic judge not enabled for this run; semantic correctness NOT established by file checks
