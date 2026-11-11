# Evaluation report — `yellow_ball_bouncing_next_to_spinning_truck`

- **Prompt:** A yellow ball bounces three times next to a green toy truck that spins around.
- **Output dir:** `/Users/kaungmyatkyaw/ISNA/outputs/20261111-115303_t4_bounce_spin_full`
- **Total wall time:** 329.9 s
- **Final MP4:** `/Users/kaungmyatkyaw/ISNA/outputs/20261111-115303_t4_bounce_spin_full/final.mp4`
- **Blender project:** `/Users/kaungmyatkyaw/ISNA/outputs/20261111-115303_t4_bounce_spin_full/yellow_ball_bouncing_next_to_spinning_truck.blend`
- **Estimated OpenAI spend (cumulative ledger):** $0.31

## Agents

| Agent | LLM? | Status | Time (s) | Fallbacks / errors |
|---|---|---|---|---|
| scene_planner | True | success | 16.376 |  |
| asset_generation | False | success | 14.783 |  |
| reconstruction | False | success | 136.438 |  |
| scene_builder | False | success | 0.078 |  |
| animation | False | success | 0.005 |  |
| audio | False | success | 0.006 |  |
| scene_builder_render | False | success | 144.376 |  |
| verification | True | success | 16.423 |  |

## Asset provenance

| Object | Provenance | Level | Mesh |
|---|---|---|---|
| yellow_ball | procedural_primitive | planner_requested_primitive | `-` |
| green_truck | triposr_kaggle | L1_full_pipeline | `mesh.ply` |

## Verification summary

| Group | Passed | Status |
|---|---|---|
| pipeline | 7/7 | pass |
| spec | 1/1 | pass |
| assets | 3/3 | pass |
| scene | 8/8 | pass |
| spatial | 1/2 | fail |
| temporal | 3/3 | pass |
| audio_sync | 3/3 | pass |
| video | 7/7 | pass |
| semantic | 1/3 | fail |

### pipeline

- **PASS** `agent:scene_planner` — success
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
- **PASS** `green_truck:mesh` — triposr_kaggle: /Users/kaungmyatkyaw/ISNA/assets/meshes/kaggle_jobs/20261111-115336-e84309/outputs/green_truck_2efa410d4410aa29/mesh.ply

### scene

- **PASS** `yellow_ball:imported` — source=primitive, faces=None, vcol=None
- **PASS** `yellow_ball:in_camera_view` — 100% of sampled vertices inside the frame at preview frame 29
- **PASS** `yellow_ball:visible_all_frames` — min visible fraction over sampled frames 100%
- **PASS** `yellow_ball:above_ground` — min z 0.000 m
- **PASS** `green_truck:imported` — source=mesh, faces=12000, vcol=Col
- **PASS** `green_truck:in_camera_view` — 100% of sampled vertices inside the frame at preview frame 29
- **PASS** `green_truck:visible_all_frames` — min visible fraction over sampled frames 100%
- **PASS** `green_truck:above_ground` — min z 0.001 m

### spatial

- **PASS** `yellow_ball beside green_truck` — gap 0.15 m, |dy| 0.00, overlap=False (frame 1)
- **FAIL** `yellow_ball left_of green_truck` — subj max-x 0.65 <= obj min-x -0.30 (frame 1)

### temporal

- **PASS** `yellow_ball:keyframes` — 1008 keyframes
- **PASS** `green_truck:keyframes` — 1008 keyframes
- **PASS** `a0:bounce_height` — max lift 0.23 m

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
- **PASS** `frames_not_blank` — [{"t": 0.0, "ok": true, "std": 25.39, "mean": 167.19}, {"t": 3.0, "ok": true, "std": 25.39, "mean": 167.18}, {"t": 5.9, "ok": true, "std": 25.46, "mean": 167.16}]

### semantic

- **PASS** `llm_judge:The yellow ball performs three distinct vertical bounces bet` — [satisfied] Frames show the ball at different heights consistent with three bounce events at the provided interaction times (1.1667, 1.8333, 2.5 s). The peak displacement visible in the mid-bounce frames is on the order of the ball size and consistent with ~0.25 m.
- **FAIL** `llm_judge:The yellow ball is positioned beside (and slightly left of) ` — [not_satisfied] In all frames the ball is positioned to the right of the truck, not to the left. The lateral gap is visible but appears larger than ~0.15 m; the 'left of' requirement is not met.
- **INFO** `llm_judge:The green toy truck spins in place continuously from 0s to 6` — [not_visually_verifiable] Frames show the truck rotating and changing orientation across the sequence, but the exact continuity over the entire 0–6 s interval and the total number of rotations (≈2) cannot be reliably measured from the discrete frames alone.
- **INFO** `llm_judge:Each bounce contact produces a corresponding bounce sound ev` — [not_visually_verifiable] Audio events cannot be determined from visual frames.
- **FAIL** `llm_judge:overall_matches_prompt` — frames at [0.0, 1.17, 1.5, 1.83, 2.5, 3.0, 4.5, 5.95]
