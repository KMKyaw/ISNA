# Evaluation report — `chair_beside_table`

- **Prompt:** A wooden chair stands beside a round table.
- **Output dir:** `/Users/kaungmyatkyaw/ISNA/outputs/20261111-114756_t3_chair_table_final`
- **Total wall time:** 155.0 s
- **Final MP4:** `/Users/kaungmyatkyaw/ISNA/outputs/20261111-114756_t3_chair_table_final/final.mp4`
- **Blender project:** `/Users/kaungmyatkyaw/ISNA/outputs/20261111-114756_t3_chair_table_final/chair_beside_table.blend`
- **Estimated OpenAI spend (cumulative ledger):** $0.255

## Agents

| Agent | LLM? | Status | Time (s) | Fallbacks / errors |
|---|---|---|---|---|
| scene_planner | True | skipped | 0 | spec loaded from outputs/m2_planner/test3_spec.json |
| asset_generation | False | success | 0.0 |  |
| reconstruction | False | success | 0.001 |  |
| scene_builder | False | success | 0.144 |  |
| animation | False | success | 0.003 |  |
| audio | False | success | 0.002 |  |
| scene_builder_render | False | success | 144.668 |  |
| verification | True | success | 8.999 |  |

## Asset provenance

| Object | Provenance | Level | Mesh |
|---|---|---|---|
| wooden_chair | triposr_kaggle_cached | L2_cached_reconstruction | `mesh.ply` |
| round_table | triposr_kaggle_cached | L2_cached_reconstruction | `mesh.ply` |

## Verification summary

| Group | Passed | Status |
|---|---|---|
| pipeline | 6/6 | pass |
| spec | 1/1 | pass |
| assets | 4/4 | pass |
| scene | 8/8 | pass |
| spatial | 1/1 | pass |
| temporal | 4/4 | pass |
| audio_sync | 0/0 | n/a |
| video | 7/7 | pass |
| semantic | 4/4 | pass |

### pipeline

- **INFO** `agent:scene_planner` — skipped
- **PASS** `agent:asset_generation` — success
- **PASS** `agent:reconstruction` — success
- **PASS** `agent:scene_builder` — success
- **PASS** `agent:animation` — success
- **PASS** `agent:audio` — success
- **PASS** `agent:scene_builder_render` — success

### spec

- **PASS** `schema_valid` — 2 objects, 0 actions, 1 relations

### assets

- **PASS** `wooden_chair:image` — /Users/kaungmyatkyaw/ISNA/assets/images/wooden_chair_006914230d6c3f2a/raw.png
- **PASS** `wooden_chair:mesh` — triposr_kaggle_cached: /Users/kaungmyatkyaw/ISNA/assets/meshes/kaggle_jobs/20261111-112042-91bdbf/outputs/wooden_chair_006914230d6c3f2a/mesh.ply
- **PASS** `round_table:image` — /Users/kaungmyatkyaw/ISNA/assets/images/round_table_a8389ec386ca5cb8/raw.png
- **PASS** `round_table:mesh` — triposr_kaggle_cached: /Users/kaungmyatkyaw/ISNA/assets/meshes/kaggle_jobs/20261111-112042-91bdbf/outputs/round_table_a8389ec386ca5cb8/mesh.ply

### scene

- **PASS** `wooden_chair:imported` — source=mesh, faces=12000, vcol=Col
- **PASS** `wooden_chair:in_camera_view` — 100% of sampled vertices inside the frame at preview frame 72
- **PASS** `wooden_chair:visible_all_frames` — min visible fraction over sampled frames 100%
- **PASS** `wooden_chair:above_ground` — min z -0.000 m
- **PASS** `round_table:imported` — source=mesh, faces=12000, vcol=Col
- **PASS** `round_table:in_camera_view` — 100% of sampled vertices inside the frame at preview frame 72
- **PASS** `round_table:visible_all_frames` — min visible fraction over sampled frames 100%
- **PASS** `round_table:above_ground` — min z -0.000 m

### spatial

- **PASS** `wooden_chair beside round_table` — gap 0.20 m, |dy| 0.00, overlap=False (frame 1)

### temporal

- **PASS** `wooden_chair:keyframes` — 1008 keyframes
- **PASS** `round_table:keyframes` — 1008 keyframes
- **PASS** `wooden_chair:static_stays_static` — drift 0.0000 m
- **PASS** `round_table:static_stays_static` — drift 0.0000 m

### audio_sync

- **INFO** `detected_onsets` — []

### video

- **PASS** `video_stream` — h264 640x480
- **PASS** `frame_count` — 144 frames (expected 144)
- **PASS** `resolution` — 640x480
- **PASS** `frame_rate` — 24/1
- **PASS** `audio_stream` — aac
- **PASS** `av_duration_match` — video 6.000s audio 6.000s expected 6.000s
- **PASS** `frames_not_blank` — [{"t": 0.0, "ok": true, "std": 31.16, "mean": 158.67}, {"t": 3.0, "ok": true, "std": 31.16, "mean": 158.68}, {"t": 5.9, "ok": true, "std": 31.16, "mean": 158.68}]

### semantic

- **PASS** `llm_judge:Both the wooden_chair and round_table are visible in the fra` — [V.satisfied] In all provided frames both the round table (left) and the wooden chair (right) are clearly visible from the front camera.
- **PASS** `llm_judge:The wooden_chair is positioned beside the round_table with a` — [V.satisfied] Across the frames the chair sits to the right of the table with a small, consistent gap between them that visually corresponds to roughly 0.2 m.
- **PASS** `llm_judge:Both objects use warm medium-brown wood appearance as descri` — [V.satisfied] The table and chair share a warm, medium-brown wood-like color and similar shading/texture in the rendered frames.
- **PASS** `llm_judge:overall_matches_prompt` — frames at [0.0, 1.5, 3.0, 4.5, 5.95]
