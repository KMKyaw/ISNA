# Presentation outline: progress presentation (≈10 slides, 10–12 min)

Figures referenced are in `docs/evidence/`. Each number here comes from
`docs/evaluation.md`; don't round them up.

1. **Title and motivation**
   - *End-to-End Audiovisual Generation Using Animatable 3D Assets*, implemented as *Agentic 3D Audiovisual Scene Generation*.
   - Neural text-to-video is expensive and struggles with object, spatial and temporal consistency. Building the video inside an explicit 3D scene makes objects persistent and controllable.

2. **Research background**
   - SceneCraft: LLM → scene graph → Blender code, with verification.
   - TripoSR: single image → mesh in under 1 s on a GPU.
   - Mora: multi-agent neural video. UniRig / Puppeteer: learned rigging.
   - What we take from each, and what we don't (no LLM-written code; the layout is deterministic).

3. **Original proposal objectives (a)–(e) and scope (a)–(f)**
   - Show the proposal's Figure 1 pipeline.
   - Mark which parts the MVP covers (table from progress_report §1).

4. **Agentic system architecture**
   - Diagram from architecture.md §2.
   - Seven agents. Only the planner (and the optional judge) use LLM reasoning; the rest are deterministic tool agents.
   - Specification / harness / verification / control, mapped to code.

5. **Scene planning and asset generation**
   - Example prompt → `scene_spec.json` (Test 2 snippet: approach → kick → roll, impact linked to the kick).
   - Closed vocabulary; first-attempt validity 5/5.
   - Generated reference images: `m3_triposr_inputs.png`.

6. **Kaggle 3D reconstruction and Blender implementation**
   - Batch flow: private dataset → private T4 kernel → outputs, verified by job id and input hashes.
   - The transformers-5.20 key-rename incident and its fix, as an example of verification at work.
   - Numbers: 0.8 s inference per image, 2.38 GB peak, 108 s per 4-image job.
   - NeRF views: `m4_triposr_nerf_views.png`.
   - Blender: axis fix, ground alignment, decimation to 12k faces, vertex colours.

7. **Demonstration**
   - Play `outputs/20261111-120923_t2_robot_kick_final/final.mp4` (with sound).
   - Contact sheets: `t2_robot_kick_final_sheet.png`, `t3_chair_table_final_sheet.png`, `t4_bounce_spin_final_sheet.png`, `t1_ball_cube_final_sheet.png`.
   - Mention that the first L1 run (`t2_robot_kick_full_sheet.png`) kicked backwards and missed sync by 98 ms; the verifier caught both.

8. **Evaluation results**
   - Verification-group table (evaluation.md §2).
   - Audio onset error 0–2 ms, against a ≈ 52 ms tolerance.
   - Spatial relations hold on measured bounding boxes; spin of 719.9° measured against 720° requested.
   - LLM judge is noisy: v1 verdicts flipped between identical renders; v2 says 3/3 matches for all scenes, but v2 is not blind. Present this honestly.
   - Measured spend: about $0.74 estimated OpenAI spend, 0.18 GPU-hours. This is a cloud-API build, not a low-resource one.

9. **Limitations and scope comparison**
   - Lumpy single-view reconstructions of smooth primitives.
   - Heuristic procedural rig instead of UniRig / Puppeteer.
   - No BGM; dialogue path untested.
   - 4-prompt evaluation; the LLM judge is not a human study.
   - Table of differences from the proposal (progress_report §4).

10. **Conclusion and remaining-work timeline**
    - The MVP runs end to end with verifiable outputs. The original scope is **not** complete; see the 5-week plan in progress_report §5.
    - Questions for the advisor: acceptance of the API-based models, and the rigging-model priority.

## Alignment with the approved proposal (deck as published)

| Proposal section | Deck slide |
|---|---|
| Title and §3 Background (consistency, controllability, agentic engineering) | 1 Cover, 2 Motivation |
| References [1]–[9] (+ Holodeck, 3D-GPT as added related work) | 3 Related work |
| Positioning against SceneCraft [2] | 4 Different goal from SceneCraft |
| §4 Objectives (a)–(e) | 5 Objectives (e marked open: cloud-API build) |
| §5 Scope (a)–(f) and out-of-scope list | 6 Scope |
| §3 Specification · harnessing · verification · control | 7 Architecture |
| Figure 1 pipeline stages | 8–9 Workflow diagrams |
| §5 Structured intermediate specification | 10 Scene planning |
| §5 Scope (d), reference [5]: rigging with an existing model | 14 Learned rigging (UniRig) |
| §5 Verification levels 1–5 | 18 Verification levels |
| §6 Expected benefits (a)–(h) | 20 Roadmap speaker notes (b, c, d, f, g, h demonstrated; a, e not established) |
