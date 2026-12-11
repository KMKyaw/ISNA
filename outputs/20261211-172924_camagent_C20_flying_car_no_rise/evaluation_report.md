# Evaluation report — `c20_flying_car_no_rise`

- **Prompt:** A car drives around the barnhouse and then flies up into the air. Keep the camera at ground level the whole time; it must not rise.
- **Output dir:** `/Users/kaungmyatkyaw/ISNA/outputs/20261211-172924_camagent_C20_flying_car_no_rise`
- **Total wall time:** 6.0 s
- **Final MP4:** `None`
- **Blender project:** `/Users/kaungmyatkyaw/ISNA/outputs/20261211-172924_camagent_C20_flying_car_no_rise/c20_flying_car_no_rise.blend`
- **Estimated OpenAI spend (cumulative ledger):** $0.74

## Content guardrail

| Stage | Method | Result | Categories |
|---|---|---|---|
| scene_spec_text | local_screen | ok | - |

## Agents

| Agent | LLM? | Status | Time (s) | Fallbacks / errors |
|---|---|---|---|---|
| scene_planner | True | skipped | 0 | spec loaded from outputs/camera_agent_eval/20261211-172513/C20_flying_car_no_rise/scene_spec_with_camera.json |
| asset_generation | False | success | 0.002 |  |
| reconstruction | False | success | 0.003 |  |
| scene_builder | False | success | 0.643 |  |
| animation | False | success | 0.005 |  |
| audio | False | success | 0.12 |  |
| scene_builder_render | False | success | 4.937 |  |
| verification | False | success | 0.002 |  |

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
| camera | 2/2 | pass |
| audio_sync | 0/0 | n/a |
| video | 0/1 | fail |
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

### camera

- **PASS** `camera:pan_fixed_position` — camera moved 0.000 m
- **PASS** `camera:pan_turns` — view direction turned up to 8.9 deg

### video

- **FAIL** `mp4_exists` — no MP4 produced

### semantic

- **INFO** `llm_judge` — semantic judge not enabled for this run; semantic correctness NOT established by file checks
