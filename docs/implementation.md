# Implementation notes

All facts below were observed during development on 2026-11-11, unless marked otherwise.

## 1. Environment (detected, not assumed)

| Item | Local | Kaggle job (from `report.json`) |
|---|---|---|
| OS | macOS 15.3.1, Apple Silicon (arm64) | Linux container |
| Python | 3.14.7 (project venv) | recorded in report |
| Blender | 5.3.0, installed with `brew install --cask blender` (it was not installed beforehand) | not used |
| FFmpeg | 7.1.1 | – |
| GPU | Apple integrated (used by EEVEE only; no local model inference) | **Tesla T4 15 GB**, CUDA capability 7.5 |
| DL stack | – | torch 2.11.0+cu130, transformers 5.20.2 |
| Kaggle CLI | 2.2.4, OAuth auth. `kaggle quota` reported GPU 27.4 h of 30 h remaining (refresh 2026-11-14) | – |
| OpenAI SDK | 3.49.0. Models chosen from `models.list()` for this key: planner `gpt-5-mini`; images `gpt-image-1-mini` (`gpt-image-1` was not available to this key) | – |

Note: the handover mentioned a local GTX 1080. This machine is an Apple Silicon Mac, so local
CUDA inference was never an option, and all 3D reconstruction ran on Kaggle as intended.

## 2. Scene specification (`src/schemas/scene.py`)

- Pydantic v2 models: `SceneSpec`, `SceneObject`, `Relationship`, `Action`, `AudioEvent`, `DialogueLine`, `CameraSpec`, `EnvironmentSpec`, plus free-text `acceptance_criteria` (from proposal §5).
- Closed enums: 6 actions, 7 relations, 6 sound types, 4 camera presets, 3 lighting presets.
- Validation rejects:
  - unknown actions, relations or references;
  - `end_time ≤ start_time`, or actions past the scene end;
  - a kick or approach without a target;
  - ids that are not lower_snake_case (so no code-like strings);
  - more than 5 objects.
- Action parameters are typed and bounded fields (`distance_m`, `angle_deg`, `count`, …); there is no free-form dict.
- The LLM sees a separate strict schema (`PlannerOutput`: all fields required, optional ones nullable) that is converted into `SceneSpec`.

## 3. Scene Planner (`src/agents/scene_planner.py`)

- `client.responses.parse(model, instructions, input, text_format=PlannerOutput, reasoning={"effort": "low"})` (Structured Outputs).
- Its output is then validated with `SceneSpec`. On failure, the validation error text is sent back for a corrected spec, up to 3 attempts. In all recorded runs the first attempt validated.
- Every call first passes the billing gate (`--allow-billable`, a persisted estimated budget, logged token usage).

## 4. Asset Generation (`src/agents/asset_generation.py`)

- Prompt template: one isolated object, full visibility, three-quarter view, plain light-grey background, soft light, no shadows, simple low-poly shapes. Characters additionally get "standing upright… legs and arms clearly visible", which helps the rig.
- Requests `background="transparent", output_format="png"`. `gpt-image-1-mini` returned real alpha for all 5 images generated. A local border flood-fill mask is the fallback (not needed so far).
- Preprocessing replicates TripoSR's reference pipeline (`tsr.utils.resize_foreground` and the grey composite in `run.py`): crop to alpha, pad square, foreground ratio 0.85, composite on 50 % grey, 512². This happens locally, so the Kaggle job never needs `rembg`.
- Cache key: `sha256(model|quality|size|prompt)[:16]`; index at `assets/images/index.json`.

## 5. Kaggle reconstruction (`kaggle/reconstruction/reconstruct.py`, `src/cloud/kaggle_runner.py`)

Flow (all through the official CLI):

1. `stage_inputs`: copy the images and write `job_manifest.json` (job_id, per-image SHA-256, params).
2. `kaggle datasets create` (private by default; no `--public`), then `kaggle datasets version` on later jobs. Poll `kaggle datasets status` until `ready`.
3. Write `kernel-metadata.json` (script kernel, `is_private: true`, `enable_gpu`, `enable_internet`, `dataset_sources`), then run `kaggle kernels push -p … -t 3600 --accelerator NvidiaTeslaT4`. A T4 was chosen deliberately: Kaggle's other default, the P100 (sm_60), is not supported by current PyTorch CUDA builds.
4. Poll `kaggle kernels status` every 30 s (1 h timeout). Then `kaggle kernels logs` and `kaggle kernels output -p …`.
5. `verify_outputs` checks:
   - `report.json` exists, and its `job_id` equals the submitted id, which rejects stale outputs;
   - every input hash matches;
   - every mesh loads in trimesh with more than 100 faces and non-zero extents.
6. Limits: at most 2 submissions per job, and a quota check (≥ 0.5 GPU-hours remaining) before submitting.

Compatibility problems found on the 2026 Kaggle image, and their fixes:

| Problem | Evidence | Fix |
|---|---|---|
| `torchmcubes` needs a CUDA C++ build | TripoSR `requirements.txt` | A shim module backed by `skimage.measure.marching_cubes`, returning the same `(x,y,z)` vertex order TripoSR expects (it swaps `[2,1,0]` afterwards). |
| Inverted face winding from the shim | Signed volume < 0 for all meshes | `mesh.invert()` when the volume is negative (logged as `faces_inverted`). |
| `rembg` is imported at module level in `tsr/utils.py` | source | Stub module. Background removal happens locally from the API alpha channel. |
| **transformers 5.20 renamed ViT parameters** (`encoder.layer.N.attention.attention.query` → `layers.N.attention.q_proj`, `intermediate.dense` → `mlp.fc1`, `output.dense` → `mlp.fc2`, …), so TripoSR's strict `load_state_dict` failed | Job `20261111-111240-15720c` (2 submissions, both failed). Downgrading to `transformers==4.44.2` also failed to install. | An explicit rename table, verified against the `modeling_vit.py` of the transformers 5.20.2 wheel, then a **strict** load (all 549 tensors, identical shapes). The registration order also changed, so naive order-based remapping would have been wrong. |
| Floaters from the shadow region | `components_total` 13 (ball) | Keep connected components with ≥ 5 % of the largest component's faces. |

Successful job `20261111-112042-91bdbf` (4 images): 195 s end to end, of which the kernel took 108 s. Model load 30.8 s; inference 0.82–0.84 s per image (5.6 s for the first, including CUDA warm-up); marching cubes at 256³ about 2.2 s per mesh; peak GPU memory 2.38 GB. Two later single-image jobs (robot `9a1d18`, truck `e84309`) also succeeded; see evaluation.md §5.

## 6. Scene Builder (`src/agents/scene_builder.py`, `src/blender/build_scene.py`)

- **Normalisation:**
  - Axis fix: TripoSR renders azimuth 0, the input view, from +X, so a raw mesh's visible front faces +X. We rotate −90° about Z so it faces the camera side (−Y). The first guess, +90°, showed the chair's back; this was caught visually and fixed.
  - Ground alignment: rest the mesh on the physically stable pose (`trimesh.poses.compute_stable_poses`, convex-hull facets) that is nearest to upright, applying only its tilt component so the facing is preserved, capped at 25°. Fallback: plane fit to the lowest vertices. Measured tilts inherited from the elevated input view were 10.5–19.0°. An earlier lowest-4 %-plane fit underestimated them (1–6°), which left the truck visibly wobbling while it spun (defect 10).
  - Uniform scale so the largest dimension equals `size_m`; origin moved to the bottom centre.
  - Decimate to ≤ 12 k faces (the proposal targets low-poly assets).
  - TripoSR vertex colours drive a Principled BSDF through a Color Attribute node.
- **Layout** (`src/agents/layout.py`):
  - Root = the most-referenced object. Relations are applied breadth-first using bounding boxes and default gaps, with inverse relations when only the subject is placed.
  - Unrelated objects use the planner's position hint, otherwise a row.
  - Approach actions get ≥ 2.2 m of travel; pairwise AABB collisions are resolved.
- **Camera:**
  - The preset direction gives the view angle.
  - Distance is fitted to the projected width/height of the motion envelope.
  - If tracking reduces the needed distance by ≥ 25 %, a **tracking camera** follows the smoothed centroid of all objects, which is part of proposal scope (e) "camera control".
- **Blender 5.3 specifics:**
  - The engine id is resolved from the enum (`BLENDER_EEVEE`).
  - Frames render to PNG and FFmpeg muxes H.264 + AAC, avoiding Blender's changing FFmpeg-output API.
  - Keyframe counts are read through `bpy_extras.anim_utils.action_get_channelbag_for_slot` (slotted actions).
  - Audio is also placed in the VSE (`sequence_editor.strips.new_sound`), so the `.blend` carries the sound.
- **Ground-truth report:**
  - Each object's world AABB is computed from evaluated vertices (including armature deformation) at sampled and event frames.
  - Camera-frustum visibility uses `world_to_camera_view`, plus keyframe counts and skeletal-deformation measurements.

## 7. Animation (`src/agents/motion.py`, `src/agents/animation.py`)

Parametric motion primitives are evaluated in scene time and sampled every frame (24 fps; frame = 1 + round(t·fps)):

| Action | Model |
|---|---|
| move | ease-in-out translation (towards target or by direction × distance) |
| approach | ease-in-out to touching distance (bbox extents along the direction + 3 cm); yaw turns to face the target in the first 20 % |
| rotate | yaw by `angle_deg` |
| roll | ease-out (decelerating) translation. **No-slip rotation** angle = distance / radius about axis Z × direction. The origin is compensated so the centre stays at radius height (an early version rotated about the bottom pivot and sank the ball into the ground; caught in a render). |
| bounce | parabolic hops with 0.6 restitution per hop; each landing is a timed `bounce` event |
| kick | wind-up lean back, then strike (lean forward + 17 cm lunge), contact at the midpoint, then recover |
| orbit | circular path around the target's centre at the current radius (the layout first pushes the actor out to clear the target's footprint + 0.6 m); `angle_deg` sweep, eased; the actor faces the circle's tangent |
| fly | ease-in-out climb to `height_m` while moving `distance_m` along the current heading; nose pitches up to 12° mid-climb, then levels |

Moving objects (`move`, `approach`, `orbit`) face their direction of travel.
**Vehicle heading alignment** (`heading_align` in `scene_builder.py`): for vehicle categories, the
mesh's long horizontal axis (PCA of the footprint) is turned onto local Y. Its nose is put at −Y,
taking the end nearer the camera side, because the image prompt asks for a front three-quarter
view. The reconstructed car drove with a 10.8° median heading error.

Causal consistency rules (logged as `timeline_adjustments`):

- A kick shorter than 0.6 s is lengthened, so it is readable at 24 fps.
- A kicked object's next roll/move/bounce that starts within 1 s of contact is re-anchored to start exactly at contact. If none exists, a derived roll is added.
- A roll with a target ends with an `arrival` contact event.

## 8. Procedural rig, experimental (proposal objective (b))

`add_procedural_rig` in `build_scene.py`, used when the planner sets `rigging: true` on a reconstructed mesh:

- A 3-bone armature (`root`, `body`, `kick_leg`) is fitted to the normalised bounding box.
- Vertex weights are geometric with smooth falloff: lower-right region → `kick_leg`, upper body → `body`, rest → `root`.
- An Armature modifier deforms the mesh. The armature object carries the object-level path; pose-bone keyframes drive the kick (wind-up 40°, strike −55°).

**What it is:** genuine skeletal deformation of an AI-reconstructed mesh, with no neural rigging model. It is verified by measurement: max vertex displacement 0.52 m, and the kick-leg centroid moves −0.30 m along local −Y, i.e. forward. The first version kicked backwards (+0.19 m); the measurement exposed it and the sign was fixed.

**What it is not:** an anatomically correct skeleton. Weights come from bounding-box heuristics, not from the mesh's actual limbs, so on a thin humanoid the deformation is coarse. UniRig/Puppeteer-style learned rigging (proposal refs [5], [6]) was not integrated.

## 8b. Learned rigging with UniRig on Kaggle (proposal scope (d), reference [5])

`kaggle/rigging/rig.py`, `src/agents/rigging.py`, and `add_learned_rig` in `build_scene.py`.

**Flow:**
1. The Reconstruction Agent exports each mesh the planner flagged with `rigging: true`. The mesh is in the same oriented frame the Scene Builder uses (Z up, front −Y).
2. It uploads the mesh to a private dataset and runs a private T4 kernel. That kernel runs UniRig's skeleton stage (autoregressive transformer, articulation-xl checkpoint), then its skinning stage (point-transformer backbone plus bone cross-attention).
3. The job returns `predict_skeleton.npz` and `predict_skin.npz`. Results are cached by input hash.
4. Locally, joints, tails and per-vertex weights are mapped from UniRig's [−1, 1] frame back to the mesh by matching bounding boxes.
5. Blender builds an armature with the predicted 22 bones and copies each vertex's top-4 weights from its nearest UniRig sample point.

**Compatibility work for the 2026 Kaggle image:**
- Kaggle runs Python 3.13 and torch 2.11; UniRig targets Python 3.11. The job creates a Python 3.11 environment with `uv`, using torch 2.4.1+cu121 (supports sm_75), spconv-cu120, and torch_scatter/torch_cluster from the PyG wheel index.
- `bpy==4.2`, needed only for file import/export, is replaced by a stub. The input `.npz` is built with UniRig's own `RawData` class, and the armature is built in local Blender 5.3.
- FlashAttention-2 does not run on the T4:
  - the skeleton transformer is switched to `sdpa`;
  - the skin backbone runs with `enable_flash: False`;
  - `flash_attn.modules.mha.MHA` is replaced by a torch module with the same parameter names and math as flash-attn v2.6.3's non-flash path, so the pretrained weights load unchanged.
- Voxel skinning uses the `open3d` backend instead of `pyrender`, so no OpenGL is needed.
- Precision is fp32, since bf16 is not native on Turing GPUs.

**Animation with the learned skeleton:**
- The kicking leg is found geometrically: a bone at 25–70 % of the height whose sub-chain (≤ 6 bones) reaches the floor on the +X side. The top of the longest such chain, the hip, is chosen.
- It is swung about the character's lateral axis. The sign is chosen so the foot moves towards local −Y (forward); wind-up is 40°, strike 55°.
- A measurement-only vertex group (`kick_leg`) records the vertices of that chain for verification.
- If no learned rig is cached, or loading fails, the procedural 3-bone rig (§8) is used and logged as a fallback.

**Measured (robot, 71,368-face TripoSR mesh):**
- Jobs `20261111-152839-bb394c` and `20261111-154023-83f306` (the second triggered by the pipeline itself): 185–220 s on a T4. That is 31 s of torch install, 53 s skeleton, 60 s skinning.
- 22 bones (spine, two 4-bone arms, two 4-bone legs).
- Skin weights on 32,768 sample points; every row sums to 1.0.
- In the scene: chain `bone_14…bone_17`, 1,031 leg vertices, max skeletal deformation 0.494 m.
- New check `kicking_foot_moves_forward`: 0.270 m forward. Both runs gave identical numbers (fixed seed).

## 9. Audio (`src/agents/audio.py`)

- **Anchoring:**
  - Contact sounds (impact/thud/bounce) attach to compatible animation contact events: linked action first, then nearest within 1.5 s.
  - Continuous sounds (roll/whoosh/footstep) attach to the start of their linked action.
  - Physical contacts the planner forgot get *derived* sounds.
  - A bug where a continuous sound "stole" a contact anchor was found in Test 1 and fixed: contact sounds are processed first, and types must be compatible.
- **Synthesis:** numpy (impact = pitch-dropping sine + noise click; bounce, thud, whoosh, footstep, roll rumble, and an engine hum that revs up over, and lasts for, its linked action). 48 kHz mono, licence: generated in this project. Dialogue uses the local macOS `say` TTS (no network, no cost). It was verified in run `t6_dialogue`: speech energy is present in the final MP4 at both scheduled times (“Watch this kick!” at 0.30 s, “Goal!” at 3.60 s), via the `dialogue_N:speech_present` checks.
- **Background music** (optional in the proposal):
  - `background_music` is one of calm, playful, upbeat or dramatic. The planner sets it when the prompt suggests a story, play or drama; a spec can also set it directly.
  - `synth_music` builds a soft bed per mood: chord pads, bass and, for playful and upbeat, a gentle arpeggio, at 72–120 bpm.
  - Every note has an attack of at least 60 ms. A unit test confirms the bed alone produces no onsets, and that an impact on top of it is still detected within 10 ms, for all four moods.
  - The music is ducked to 35 % under dialogue (0.15 s ramps) and written as a separate stem.
  - Verification projects the decoded MP4 audio onto the stem. Least-squares gain must be 0.8–1.2 (measured 0.97 and 0.99). Speech is then checked on the mix with the stem removed, and the stem's level during speech must be at most 60 % of its level just before (measured 0.31).
- The WAV length is exactly `n_frames / fps`; FFmpeg muxes with `-t duration`.

## 10. Verification (`src/agents/verification.py`)

- Nine groups; see architecture.md.
- **Audio-sync** decodes the AAC track back out of the final MP4 and detects onsets: a first-difference (high-pass) RMS envelope at 2 ms hop, with an adaptive threshold of 5× the preceding 60 ms background, so an impact on top of a rolling rumble is still found. The measured onsets are compared with animation event times, with a tolerance of 1 frame + 10 ms (≈ 52 ms).
- The **semantic** group optionally sends evenly spaced frames, plus frames at interaction events, to `gpt-5-mini` with the planner's acceptance criteria. It returns satisfied / not_satisfied / not_visually_verifiable per criterion, and is reported as a model judgement.

## 11. Content guardrail (`src/utils/safety.py`)

OpenAI's models and image API apply their own safety systems. This gate covers the paths
those systems don't, and makes a block stop the run cleanly:

| Gate | When | How |
|---|---|---|
| Input | before planning, i.e. before any billable call | OpenAI Moderation API (`omni-moderation-latest`, free) on the prompt |
| Output | after planning, and after loading a saved `--spec` | moderation on every free-text field: prompt, description, object descriptions, dialogue (which otherwise goes to the local TTS), acceptance criteria |
| Planner refusal | when the planner model refuses | detected in the Responses output; the run stops (no schema-repair retries) |
| Image safety | when the image API blocks a request | the request uses `moderation="auto"`; a `moderation_blocked` error stops the run, and no primitive is substituted |
| Fallback | moderation API unavailable (no key, network) | a narrow local keyword screen (graphic violence, sexual content, minors, self-harm, hate, weapon-making) |

**Thresholds.** Severe categories (sexual/minors, self-harm, graphic violence, threats,
violent illicit content) block whenever OpenAI flags them. Milder categories (plain
`violence`, harassment, hate, sexual, illicit) block only when their score is at least
0.7. This was added after the default flag blocked our own robot-kick demo: it fired on
"a robot capable of kicking" (score 0.40) and on "Watch this kick!" in a criterion (0.43).
With the thresholds, all six project scene specs pass, and the graphic-violence and
self-harm test prompts are still blocked (`docs/evidence/guardrail/guardrail_live_check_v2.txt`).

A blocked agent gets status `blocked`. It is never retried, and no fallback geometry is
used. The run summary and the evaluation report list each check: stage, method,
categories. The flagged text itself is not repeated in logs beyond the run's own prompt field.

Measured on 2026-11-11 (`docs/evidence/guardrail/`):
- All 5 project prompts passed moderation, with no false positives.
- A graphic-violence prompt and a self-harm prompt were flagged (`violence/graphic`; `self-harm`).
- The graphic-violence prompt run from the CLI with `--allow-billable` stopped in 1.3 s with the cost ledger unchanged.
- A saved spec whose dialogue described self-harm was blocked at `scene_spec_text`.
- Offline, the local screen flagged a graphic prompt and passed a benign one.

Limits: this is a small guardrail, not a complete content-safety system. Moderation is a
classifier with its own error rates. The local screen is a short keyword list. Rendered
frames are not moderated.

## 12. Development log of defects caught by our own checks

| # | Defect | Caught by | Fix |
|---|---|---|---|
| 1 | Rolling ball sank into the ground (rotation about the bottom pivot) | baseline render inspection | origin compensation in the motion model |
| 2 | Kaggle job failed: transformers 5.x key names | job report (strict load) | rename table + strict load |
| 3 | Reconstructed chair faced away | preview render | axis fix −90° (TripoSR azimuth-0 convention) |
| 4 | Impact sound left at the planner time (roll sound stole the anchor) | audio_sync check vs animation contact | anchoring order + type compatibility |
| 5 | Impact onset masked by the overlapping roll sound (98 ms error) | audio_sync measured from MP4 | high-pass + adaptive onset detector; roll sound anchored to its action start |
| 6 | Procedural kick swung backwards | `kick_leg_centroid_shift_local` > 0 | bone-angle sign flipped, re-measured |
| 7 | Objects tiny in wide-motion scenes | contact sheet | tracking camera |
| 8 | Judge marked audio criteria "false" and penalised 0.1 s timing shifts | semantic group | three-valued verdict + actual event times given to the judge (v1 → v2 judge prompt; see evaluation §3 for the non-blind caveat) |
| 9 | `beside` applied before `left_of` → left_of violated (T4 L1 run) | spatial group | directional relations solved before side-agnostic ones; unit test |
| 10 | Truck wobbled while spinning (residual 19° tilt) | contact sheet; stable-pose analysis | stable-pose ground alignment |
| 11 | Rotate actions were not verified at all | review of the T4 report | Blender reports per-frame heading; `rotation_angle` check (719.9° measured vs 720°) |
| 12 | `near`/`beside` checks ignored the planner's requested gap (T5) | spatial group vs spec | limit = max(default, 1.25 × requested gap) |
| 13 | Ground-plane edge visible and mostly-empty sky in wide/tall scenes (T5) | contact sheet | ground enlarged to 400 m; tracking camera also triggers when the action centre moves > 15 % of the camera distance |
