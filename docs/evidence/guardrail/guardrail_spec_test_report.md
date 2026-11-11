# Evaluation report — `guardrail_spec_test`

- **Prompt:** A red ball rolls toward a blue cube.
- **Output dir:** `/Users/kaungmyatkyaw/ISNA/outputs/20261111-131056_guardrail_spec_test`
- **Total wall time:** 1.0 s
- **Final MP4:** `None`
- **Blender project:** `/Users/kaungmyatkyaw/ISNA/outputs/20261111-131056_guardrail_spec_test/guardrail_spec_test.blend`
- **Estimated OpenAI spend (cumulative ledger):** $0.74
- **ABORTED:** blocked by content guardrail at scene_spec_text (openai_moderation: self-harm, self-harm/intent, violence)

## Content guardrail

| Stage | Method | Result | Categories |
|---|---|---|---|
| scene_spec_text | openai_moderation | BLOCKED | self-harm, self-harm/intent, violence |

## Agents

| Agent | LLM? | Status | Time (s) | Fallbacks / errors |
|---|---|---|---|---|
| scene_planner | True | skipped | 0 | spec loaded from scenes/guardrail_spec_test.json |

## Asset provenance

| Object | Provenance | Level | Mesh |
|---|---|---|---|
