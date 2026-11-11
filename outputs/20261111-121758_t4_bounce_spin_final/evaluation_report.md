# Evaluation report — `yellow_ball_bouncing_next_to_spinning_truck`

- **Prompt:** A yellow ball bounces three times next to a green toy truck that spins around.
- **Output dir:** `/Users/kaungmyatkyaw/ISNA/outputs/20261111-121758_t4_bounce_spin_final`
- **Total wall time:** 171.9 s
- **Final MP4:** `/Users/kaungmyatkyaw/ISNA/outputs/20261111-121758_t4_bounce_spin_final/final.mp4`
- **Blender project:** `/Users/kaungmyatkyaw/ISNA/outputs/20261111-121758_t4_bounce_spin_final/yellow_ball_bouncing_next_to_spinning_truck.blend`
- **Estimated OpenAI spend (cumulative ledger):** $0.41

## Agents

| Agent | LLM? | Status | Time (s) | Fallbacks / errors |
|---|---|---|---|---|
| scene_planner | True | skipped | 0 | spec loaded from outputs/20261111-115303_t4_bounce_spin_full/scene_spec.json |
| asset_generation | False | success | 0.0 |  |
| reconstruction | False | success | 0.0 |  |
| scene_builder | False | success | 1.299 |  |
| animation | False | success | 0.004 |  |
| audio | False | success | 0.006 |  |
| scene_builder_render | False | success | 148.711 |  |
| verification | True | success | 20.764 |  |

## Asset provenance

| Object | Provenance | Level | Mesh |
|---|---|---|---|
| yellow_ball | procedural_primitive | planner_requested_primitive | `-` |
| green_truck | triposr_kaggle_cached | L2_cached_reconstruction | `mesh.ply` |

## Verification summary

| Group | Passed | Status |
|---|---|---|
| pipeline | 6/6 | pass |
| spec | 1/1 | pass |
| assets | 3/3 | pass |
| scene | 8/8 | pass |
| spatial | 2/2 | pass |
| temporal | 4/4 | pass |
| audio_sync | 3/3 | pass |
| video | 7/7 | pass |
| semantic | 0/1 | fail |

### pipeline

- **INFO** `agent:scene_planner` — skipped
- **PASS** `agent:asset_generation` — success
- **PASS** `agent:reconstruction` — success
- **PASS** `agent:scene_builder` — success
- **PASS** `agent:animation` — success
- **PASS** `agent:audio` — success
- **PASS** `agent:scene_builder_render` — success

### spec

- **PASS** `schema_valid` — 2 objects, 2 actions, 2 relations

### assets

- **PASS** `yellow_ball:primitive` — planner requested procedural primitive
- **PASS** `green_truck:image` — /Users/kaungmyatkyaw/ISNA/assets/images/green_truck_2efa410d4410aa29/raw.png
- **PASS** `green_truck:mesh` — triposr_kaggle_cached: /Users/kaungmyatkyaw/ISNA/assets/meshes/kaggle_jobs/20261111-115336-e84309/outputs/green_truck_2efa410d4410aa29/mesh.ply

### scene

- **PASS** `yellow_ball:imported` — source=primitive, faces=None, vcol=None
- **PASS** `yellow_ball:in_camera_view` — 100% of sampled vertices inside the frame at preview frame 29
- **PASS** `yellow_ball:visible_all_frames` — min visible fraction over sampled frames 100%
- **PASS** `yellow_ball:above_ground` — min z 0.000 m
- **PASS** `green_truck:imported` — source=mesh, faces=12000, vcol=Col
- **PASS** `green_truck:in_camera_view` — 100% of sampled vertices inside the frame at preview frame 29
- **PASS** `green_truck:visible_all_frames` — min visible fraction over sampled frames 100%
- **PASS** `green_truck:above_ground` — min z -0.000 m

### spatial

- **PASS** `yellow_ball beside green_truck` — gap 0.30 m, |dy| 0.00, overlap=False (frame 1)
- **PASS** `yellow_ball left_of green_truck` — subj max-x -0.60 <= obj min-x -0.30 (frame 1)

### temporal

- **PASS** `yellow_ball:keyframes` — 1008 keyframes
- **PASS** `green_truck:keyframes` — 1008 keyframes
- **PASS** `a0:bounce_height` — max lift 0.23 m
- **PASS** `a1:rotation_angle` — measured heading change 719.9 deg vs requested 720.0 deg (27 samples)

### audio_sync

- **PASS** `s0_bounce:onset_vs_event` — expected 1.167s (anim event a0_bounce1 frame 29), measured onset 1.166s, error 0.7 ms (tol 52 ms)
- **PASS** `s1_bounce:onset_vs_event` — expected 1.833s (anim event a0_bounce2 frame 45), measured onset 1.832s, error 1.3 ms (tol 52 ms)
- **PASS** `s2_bounce:onset_vs_event` — expected 2.500s (anim event a0_bounce3 frame 61), measured onset 2.5s, error 0.0 ms (tol 52 ms)
- **INFO** `detected_onsets` — [1.166, 1.832, 2.5]

### video

- **PASS** `video_stream` — h264 640x480
- **PASS** `frame_count` — 144 frames (expected 144)
- **PASS** `resolution` — 640x480
- **PASS** `frame_rate` — 24/1
- **PASS** `audio_stream` — aac
- **PASS** `av_duration_match` — video 6.000s audio 6.000s expected 6.000s
- **PASS** `frames_not_blank` — [{"t": 0.0, "ok": true, "std": 23.45, "mean": 168.11}, {"t": 3.0, "ok": true, "std": 23.46, "mean": 168.11}, {"t": 5.9, "ok": true, "std": 23.49, "mean": 168.09}]

### semantic

- **INFO** `llm_judge:The yellow ball performs three distinct vertical bounces bet` — [not_visually_verifiable] The frames show three bounce events at the expected interaction times (contacts at ~1.17s, 1.83s, 2.5s) so the count and timing of three vertical bounces between 0.5s and 2.5s is visually supported. However the exact bounce height in meters (~0.25 m) cannot be measured from
- **INFO** `llm_judge:The yellow ball is positioned beside (and slightly left of) ` — [not_visually_verifiable] The ball is consistently to the left of and beside the truck in the frames, so the spatial relationship (left/next-to) is visually satisfied. The precise gap distance (~0.15 m) cannot be determined from the images alone.
- **INFO** `llm_judge:The green toy truck spins in place continuously from 0s to 6` — [not_visually_verifiable] Sequential frames show the truck changing orientation, indicating it is rotating in place across the sequence. However the continuity of rotation across the entire 0–6s interval and the exact number of rotations (about two) cannot be verified precisely from the sampled fram
- **INFO** `llm_judge:Each bounce contact produces a corresponding bounce sound ev` — [not_visually_verifiable] Sound events cannot be judged from still image frames.
- **FAIL** `llm_judge:overall_matches_prompt` — frames at [0.0, 1.17, 1.5, 1.83, 2.5, 3.0, 4.5, 5.95]
