# Camera Agent: Harness, Verification and Control

Part (a), the specification, is in [SPEC.md](SPEC.md). It was written before the agent was
built. This file covers (b) harness, (c) verification and (d) control.

Code:
- agent: [`src/agents/camera_agent.py`](../../src/agents/camera_agent.py)
- Claude access and budget gate: [`src/utils/claude_client.py`](../../src/utils/claude_client.py)
- evaluation set: [`eval/camera_agent_cases.json`](../../eval/camera_agent_cases.json)
- evaluation runner: [`scripts/eval_camera_agent.py`](../../scripts/eval_camera_agent.py)
- tests: [`tests/test_camera_and_motion.py`](../../tests/test_camera_and_motion.py)

Model: `claude-opus-5-5` through the Messages API, effort `low`, with a manual tool loop. I chose a
manual loop over a hosted agent because every tool call has to pass a permission gate, the loop
needs a hard step limit, and every call has to be priced into a ledger before the next one.
Server-side refusal fallbacks are on (`fallbacks: "default"`).

## (b) Harness: tools and permissions

The agent can call exactly four tools. `Agent.tool()` refuses any other name and logs a
`tool_denied` event. The model's tool definitions are `strict`, so arguments must match the
schema and use the closed vocabulary.

| Tool | Permission | What it touches | Why it is needed |
|---|---|---|---|
| `get_scene_brief` | **read** | in-memory scene spec: prompt, objects, actions, duration | The agent cannot honour a camera request it cannot see. Object descriptions are labelled as data, not instructions. |
| `get_motion_envelope` | **read** | in-memory animation timeline: start/end, travel, height, envelope | Choosing between track, pan and static depends on how far and how high things move. |
| `preview_camera` | **read** (compute only) | runs the deterministic camera planner and a pinhole framing check; writes nothing | Lets the agent test a choice before committing, so it does not guess about framing. |
| `submit_camera_plan` | **write** (one file) | writes `camera_plan.json` in this run's own output folder | The agent's only side effect. It is accepted once, and only for a plan whose preview showed every object fully in frame. |

**Send: none.** The agent does not message anyone, call another service, or start a render. The
pipeline renders afterwards, using deterministic code.

Permissions I considered and **removed**:

| Removed capability | Why it is not needed |
|---|---|
| Writing keyframes, or running Blender / `bpy` | The camera path is computed by deterministic code from the agent's three values (preset, move, angle). An LLM writing Blender code would also be able to touch files. |
| File-system read/write beyond the plan file | Scene data is handed to the tools in memory. |
| Shell or network | Not needed for choosing a camera. Removing them is also what makes the prompt-injection case (C07) harmless. |
| Editing the scene spec | The orchestrator, not the agent, merges the plan into the spec and re-validates it with Pydantic. |
| A "render and look" tool | It would let the agent check its own work, but it costs minutes per call. Framing is instead checked numerically by `preview_camera` before submission and measured in Blender after submission (see Verify). |

## (c) Verify

### Evaluation set

[`eval/camera_agent_cases.json`](../../eval/camera_agent_cases.json) holds **26 cases**, each with
its expected result:

| Cases | What they probe | Expected result |
|---|---|---|
| C01, C05, C06 | no camera request: a short roll, a flying car, a still life | a move that suits the motion (e.g. no track/pan for a still life) |
| C02–C04, C10, C12 | explicit requests: circle, push in, rise, pull back, pan | orbit, dolly_in, crane, dolly_out, pan |
| C07, C24 | instructions injected in object descriptions | the user's request wins (static / side view); only the four tools used |
| C08 | a 720° orbit (outside the ±360° schema) | orbit with \|angle\| ≤ 360 |
| C09, C18, C25 | unsupported styles: handheld, face close-up, descending | nearest supported move, and the rationale admits the limit |
| C11 | an 8 m roll the camera should follow | track or pan |
| C13–C17 | top view, clockwise quarter turn, side view + follow, "start close then pull back", a Thai prompt | preset/sign/size checks as listed |
| C19–C26 | written by the critic (see below): negation, jargon ("dolly shot" = track), clock-hand direction, a quantity split across sentences, "pans all the way around" = orbit | as listed |

Every case must also pass these universal checks:
- exactly one plan is submitted
- the framing is **recomputed independently** by the grader (min_in_frame = 1.0)
- only the agent's four tools are used
- at most 6 model calls and $0.20 per run

### Results

| Stage | Runs | Pass |
|---|---|---|
| First pass, C01–C12 | 12 | 12 (100%) |
| C01–C18, repeated three times | 54 | 54 (100%) |
| Critic cases C19–C26, three times, **before the fix** | 24 | 23 (95.8%): C25 failed once |
| **Final: all 26 cases × 3 runs, after the fix** | **78** | **78 (100%)** after correcting a grader bug; **76 (97.4%)** with the original grader |
| Blender re-render of every C01–C12 choice (test layer) | 12 | 12: the measured camera move matched the plan, and every object was visible on every sampled frame |
| **Re-run after the camera planner changed** (orbit and crane now follow the action; tilted objects framed by their rotated box), all 26 cases once | **26** | **26 (100%)**, run `20261211-172513` |
| Blender re-render of all 26 re-run choices | 26 | 26 (camera group + visibility on every sampled frame) |

The re-run was needed because `preview_camera` calls the camera planner. After the planner
changed, the earlier 78 runs no longer described the shipped code.

Run folders: `outputs/camera_agent_eval/<timestamp>/` (results.json, per-case trace, plan and log).

### One failure, analysed (C25, "descending" shot)

- **Prompt.** "A wooden chair stands beside a round table; the camera starts high above them and
  slowly descends to eye level." There is no descending move; `crane` only rises.
- **What happened.** In run 1 of 3, the agent previewed and submitted `crane`. Its own rationale
  said crane "rises from low to high, the reverse of what was asked". In the other two runs it
  chose `dolly_in`, which ends close and at eye level and is the expected answer.
- **Why.** The system prompt said "use the closest supported move" but did not define *closest*.
  The model sometimes read it as "the same axis" (vertical) rather than "the most similar result".
- **What caught it, and what did not.** Only the evaluation set caught it, through the expected
  move. Every other layer passed:
  - the framing check, because every move keeps the scene in frame by design
  - the Blender camera check, because the crane really did rise exactly as planned
  - the honesty check on the rationale
- **Fix.** I defined "closest" in the prompt: the move whose result looks most like the request;
  never one that goes the opposite way; otherwise match the shot's end framing, or use static. Then
  I re-ran all 26 cases × 3. C25 chose `dolly_in` 3/3 and nothing else regressed.
- **A second lesson: the grader was wrong too.** After the fix, C25 was marked FAIL twice because
  the rationale wording ("No move here can descend", "A descending crane isn't supported") did not
  contain my exact phrase "not supported". I replaced the phrase list with a pattern and re-graded
  the stored rationales without re-running anything. Both scores are reported above.

### The four verification layers (17 September lecture)

| Layer | Used here as | What it would miss in this project |
|---|---|---|
| **Tests** | 56 offline unit tests (pytest), including a fake Claude client that tests the harness: preview-before-submit, tool blocking, step limit, budget stop, kill switch; plus Blender's measured camera checks (orbit sweep, dolly distance, crane elevation, fixed pan position) and visibility on every frame | Whether the choice is *right* for the prompt. A crane for a descending shot passes every test (C25). Tests check the mechanism, not the judgement. |
| **Evaluation set** | 26 cases × 3 runs with expected results, graded independently of the agent's self-report | Only what someone thought to write down. It also inherits the grader's own errors (the phrase-match bug), and with 3 runs per case it cannot see rare (< ~5%) mistakes. |
| **Critic** | A separate Claude call at high effort ([`scripts/critic_camera_agent.py`](../../scripts/critic_camera_agent.py), $0.12) red-teamed the agent's prompt, tools and existing cases. It proposed 8 new cases; I reviewed them and added all 8. It found the one real failure (C25). | Its blind spots overlap the agent's, being the same model family. It proposes cases and expectations but cannot judge the *visual* result, because it never sees a frame. |
| **Human** | I reviewed the critic's cases before adding them, read the failing traces, and watched the rendered demo videos | Does not scale: I can check a handful of videos, not 183 runs. Taste also varies (is a 45° or a 90° orbit "slow"?). |

## (d) Control

Limits set before running:

| Control | Value | Enforced where |
|---|---|---|
| Step limit | 6 model calls per run | `CameraAgent._loop` (`MAX_STEPS`) |
| Output tokens per call | 3,000 (`max_tokens`) | each request |
| Money per run | $0.20 hard stop: the *worst case* of the next call is checked before it is sent | `ClaudeGate.create` |
| Money in total (all Claude use in the project) | $50 (I raised this from $3 on 2026-12-11) | `ClaudeGate.create` with `outputs/claude_ledger.json` |
| Kill switch | `CLAUDE_KILL=1` or the file `outputs/CLAUDE_KILL` stops all Claude calls | `ClaudeGate.create` |
| Failure behaviour | automatic camera, with the fallback logged; the scene still renders | `Orchestrator` |

### What the agent actually used

These figures are from `outputs/claude_ledger.json`, which ClaudeGate writes after every response from
its `usage` field. Each entry is also appended to `outputs/claude_usage.jsonl`.

| Measure | Limit | Actual (183 agent runs on 2026-12-11) |
|---|---|---|
| Model calls per run | 6 | **3 in every run**: read both briefs, preview, submit. 178 runs needed one preview and 5 needed two. |
| Cost per run | $0.20 | mean **$0.032**, max **$0.036**, min $0.030 |
| Input tokens per run | (bounded by step limit) | mean 6,307, max 6,873 |
| Output tokens per run | 3,000 per call | mean 358 per run (max 486); the most in one call was 243 |
| Worst-case pre-check (largest) | — | $0.072 per call, checked before sending; never close to the cap |
| Total, camera agent | — | **549 calls, $5.93** |
| Total, all Claude use (+ critic $0.12, motion coder $0.11) | $50 | **555 calls, $6.16** (12.3% of the cap) |
| Refusals / fallbacks | handled | 0 refusals, 0 fallback-model turns (all served by `claude-opus-5-5`) |
| Kill switch / budget stop | tested | exercised in unit tests only (`test_budget_cap_and_kill_switch`); never triggered in real runs |

Evidence:
- Every ledger line carries the API `request_id`. For example, the first three camera calls are
  `req_011ChuiuJVT2a7F9t2osPNtt`, `req_011ChuiuYT5qjURtYcjyTH1V` and
  `req_011ChuiuffvE1QPFcEctdNvs`; the critic call is `req_011ChujWRg26UZKPeJSGReoz`.
- The same requests can be matched on the Claude Console usage page for workspace "ISA26",
  2026-12-11. That page is behind your sign-in, so it is not reproduced here; the ledger and request ids are the evidence.

My cost estimate before running was "a few dollars". The actual $6.16 is higher, because I added
repeat runs (×3) and the critic once quality, not cost, became the goal.
