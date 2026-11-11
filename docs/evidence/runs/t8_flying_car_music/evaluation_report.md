# Evaluation report — `flying_car_music`

- **Prompt:** A car driving around the barnhouse and then fly up into the air as a flying car
- **Output dir:** `/Users/kaungmyatkyaw/ISNA/outputs/20261111-151051_t8_flying_car_music`
- **Total wall time:** 157.5 s
- **Final MP4:** `/Users/kaungmyatkyaw/ISNA/outputs/20261111-151051_t8_flying_car_music/final.mp4`
- **Blender project:** `/Users/kaungmyatkyaw/ISNA/outputs/20261111-151051_t8_flying_car_music/flying_car_music.blend`
- **Estimated OpenAI spend (cumulative ledger):** $0.74

## Content guardrail

| Stage | Method | Result | Categories |
|---|---|---|---|
| scene_spec_text | openai_moderation | ok | - |

## Agents

| Agent | LLM? | Status | Time (s) | Fallbacks / errors |
|---|---|---|---|---|
| scene_planner | True | skipped | 0 | spec loaded from scenes/flying_car_music.json |
| asset_generation | False | success | 0.001 |  |
| reconstruction | False | success | 0.002 |  |
| scene_builder | False | success | 1.25 |  |
| animation | False | success | 0.005 |  |
| audio | False | success | 0.128 |  |
| scene_builder_render | False | success | 152.515 |  |
| verification | False | success | 0.761 |  |

## Asset provenance

| Object | Provenance | Level | Mesh |
|---|---|---|---|
| barnhouse | triposr_kaggle_cached | L2_cached_reconstruction | `mesh.ply` |
| car | triposr_kaggle_cached | L2_cached_reconstruction | `mesh.ply` |

## Verification summary

| Group | Passed | Status |
|---|---|---|
| pipeline | 6/6 | pass |
| spec | 1/1 | pass |
| assets | 4/4 | pass |
| scene | 8/8 | pass |
| spatial | 2/2 | pass |
| temporal | 7/7 | pass |
| audio_sync | 1/1 | pass |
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

- **PASS** `schema_valid` — 2 objects, 2 actions, 2 relations

### assets

- **PASS** `barnhouse:image` — /Users/kaungmyatkyaw/ISNA/assets/images/barnhouse_54e6d5af5c40ac6c/raw.png
- **PASS** `barnhouse:mesh` — triposr_kaggle_cached: /Users/kaungmyatkyaw/ISNA/assets/meshes/kaggle_jobs/20261111-124237-2cf168/outputs/barnhouse_54e6d5af5c40ac6c/mesh.ply
- **PASS** `car:image` — /Users/kaungmyatkyaw/ISNA/assets/images/car_cca13bfe1b3951ef/raw.png
- **PASS** `car:mesh` — triposr_kaggle_cached: /Users/kaungmyatkyaw/ISNA/assets/meshes/kaggle_jobs/20261111-124237-2cf168/outputs/car_cca13bfe1b3951ef/mesh.ply

### scene

- **PASS** `barnhouse:imported` — source=mesh, faces=12000, vcol=Col
- **PASS** `barnhouse:in_camera_view` — 100% of sampled vertices inside the frame at preview frame 96
- **PASS** `barnhouse:visible_all_frames` — min visible fraction over sampled frames 100%
- **PASS** `barnhouse:above_ground` — min z -0.003 m
- **PASS** `car:imported` — source=mesh, faces=12000, vcol=Col
- **PASS** `car:in_camera_view` — 100% of sampled vertices inside the frame at preview frame 96
- **PASS** `car:visible_all_frames` — min visible fraction over sampled frames 100%
- **PASS** `car:above_ground` — min z -0.002 m

### spatial

- **PASS** `car right_of barnhouse` — subj min-x 4.74 >= obj max-x 3.00 (frame 1)
- **PASS** `car near barnhouse` — gap 1.74 m (limit 2.50 m), overlap=False (frame 1)

### temporal

- **PASS** `barnhouse:keyframes` — 1344 keyframes
- **PASS** `car:keyframes` — 1344 keyframes
- **PASS** `a0:orbit_sweep` — measured 357.5 deg around barnhouse vs requested 360.0 deg
- **PASS** `a0:orbit_clears_target` — minimum gap to barnhouse footprint 0.46 m
- **PASS** `a1:fly_altitude` — lowest point reaches 7.99 m above ground (requested climb 8.00 m)
- **PASS** `a0:faces_travel_direction` — median heading error 10.8 deg over 19 moving samples
- **PASS** `barnhouse:static_stays_static` — drift 0.0000 m

### audio_sync

- **INFO** `detected_onsets` — []
- **PASS** `music_bed_present` — upbeat bed at 120 bpm: stem RMS 0.064; its gain in the decoded MP4 mix is 0.99 (expected 1.0)

### video

- **PASS** `video_stream` — h264 640x480
- **PASS** `frame_count` — 192 frames (expected 192)
- **PASS** `resolution` — 640x480
- **PASS** `frame_rate` — 24/1
- **PASS** `audio_stream` — aac
- **PASS** `av_duration_match` — video 8.000s audio 8.000s expected 8.000s
- **PASS** `frames_not_blank` — [{"t": 0.0, "ok": true, "std": 18.44, "mean": 167.69}, {"t": 4.0, "ok": true, "std": 17.17, "mean": 167.96}, {"t": 7.9, "ok": true, "std": 18.23, "mean": 167.82}]

### semantic

- **INFO** `llm_judge` — semantic judge not enabled for this run; semantic correctness NOT established by file checks
