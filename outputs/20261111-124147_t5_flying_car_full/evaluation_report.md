# Evaluation report — `flying_car_orbit`

- **Prompt:** A car driving around the barnhouse and then fly up into the air as a flying car
- **Output dir:** `/Users/kaungmyatkyaw/ISNA/outputs/20261111-124147_t5_flying_car_full`
- **Total wall time:** 386.2 s
- **Final MP4:** `/Users/kaungmyatkyaw/ISNA/outputs/20261111-124147_t5_flying_car_full/final.mp4`
- **Blender project:** `/Users/kaungmyatkyaw/ISNA/outputs/20261111-124147_t5_flying_car_full/flying_car_orbit.blend`
- **Estimated OpenAI spend (cumulative ledger):** $0.72

## Agents

| Agent | LLM? | Status | Time (s) | Fallbacks / errors |
|---|---|---|---|---|
| scene_planner | True | success | 17.648 |  |
| asset_generation | False | success | 30.838 |  |
| reconstruction | False | success | 181.335 |  |
| scene_builder | False | success | 0.623 |  |
| animation | False | success | 0.005 |  |
| audio | False | success | 0.027 |  |
| scene_builder_render | False | success | 140.239 |  |
| verification | True | success | 14.388 |  |

## Asset provenance

| Object | Provenance | Level | Mesh |
|---|---|---|---|
| barnhouse | triposr_kaggle | L1_full_pipeline | `mesh.ply` |
| car | triposr_kaggle | L1_full_pipeline | `mesh.ply` |

## Verification summary

| Group | Passed | Status |
|---|---|---|
| pipeline | 7/7 | pass |
| spec | 1/1 | pass |
| assets | 4/4 | pass |
| scene | 8/8 | pass |
| spatial | 1/2 | fail |
| temporal | 7/7 | pass |
| audio_sync | 0/0 | n/a |
| video | 7/7 | pass |
| semantic | 4/4 | pass |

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

- **PASS** `barnhouse:image` — /Users/kaungmyatkyaw/ISNA/assets/images/barnhouse_54e6d5af5c40ac6c/raw.png
- **PASS** `barnhouse:mesh` — triposr_kaggle: /Users/kaungmyatkyaw/ISNA/assets/meshes/kaggle_jobs/20261111-124237-2cf168/outputs/barnhouse_54e6d5af5c40ac6c/mesh.ply
- **PASS** `car:image` — /Users/kaungmyatkyaw/ISNA/assets/images/car_cca13bfe1b3951ef/raw.png
- **PASS** `car:mesh` — triposr_kaggle: /Users/kaungmyatkyaw/ISNA/assets/meshes/kaggle_jobs/20261111-124237-2cf168/outputs/car_cca13bfe1b3951ef/mesh.ply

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
- **FAIL** `car near barnhouse` — gap 1.74 m, overlap=False (frame 1)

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

### video

- **PASS** `video_stream` — h264 640x480
- **PASS** `frame_count` — 192 frames (expected 192)
- **PASS** `resolution` — 640x480
- **PASS** `frame_rate` — 24/1
- **PASS** `audio_stream` — aac
- **PASS** `av_duration_match` — video 8.000s audio 8.000s expected 8.000s
- **PASS** `frames_not_blank` — [{"t": 0.0, "ok": true, "std": 17.44, "mean": 161.28}, {"t": 4.0, "ok": true, "std": 17.05, "mean": 161.32}, {"t": 7.9, "ok": true, "std": 16.92, "mean": 161.7}]

### semantic

- **PASS** `llm_judge:The car completes a full 360-degree orbit around the barnhou` — [satisfied] Frames at 0s, 2s, and 4s show the car moving from the right side of the barn to the left and then back toward the right, indicating a full orbit was completed within the first 5s.
- **INFO** `llm_judge:An engine sound starts at 0s and is audible while the car is` — [not_visually_verifiable] Sound cannot be judged from the visual frames alone.
- **PASS** `llm_judge:At 5s the car lifts off and flies upward, reaching about 8 m` — [satisfied] Frames show the car on the ground at 4s and clearly airborne by 6s, consistent with a lift-off around 5s. Exact height (≈8 m by 8s) cannot be measured from the images, but the qualitative lift and substantial ascent are visible.
- **INFO** `llm_judge:A whoosh sound is heard at the start of the takeoff (linked ` — [not_visually_verifiable] Presence of a whoosh sound cannot be determined from still frames.
- **PASS** `llm_judge:The car begins to the right of the barnhouse and is near it ` — [satisfied] The 0s frame clearly shows the car positioned to the right of the barn and close to it; the exact distance (≈2 m) is not measurable from the images.
- **PASS** `llm_judge:overall_matches_prompt` — frames at [0.0, 2.0, 4.0, 6.0, 7.95]
