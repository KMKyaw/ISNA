"""Agent 1 - Scene Planner (genuine LLM reasoning).

Natural-language prompt -> validated ``SceneSpec`` using OpenAI Structured
Outputs (schema-constrained decoding) followed by Pydantic validation with
cross-reference checks. Validation errors are fed back to the model for a
bounded number of repair attempts (specification -> verification -> repair).

Borrowed from SceneCraft: LLM-based scene understanding into an explicit scene
graph of objects + spatial relations. Different from SceneCraft: the LLM never
writes Blender code; it only fills a closed-vocabulary schema.
"""
from __future__ import annotations

import json
import re
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field, ValidationError

from config import settings
from src.schemas.scene import (ActionType, AssetType, CameraMove, CameraPreset, LightingPreset, MusicMood,
                               PrimitiveShape, RelationType, SceneSpec, SoundType)
from src.utils.agent_base import Agent
from src.utils.openai_client import EST_COST, pick_model, with_retries
from src.utils.safety import SafetyBlocked, is_refusal

# ---------------------------------------------------------------- LLM-facing schema
# Strict structured outputs: every field required, optional values are nullable.


class LObject(BaseModel):
    id: str = Field(description="lower_snake_case unique id, e.g. 'robot', 'red_ball'")
    description: str = Field(description="short visual description used to generate a reference image")
    category: str = Field(description="one-word class: robot, ball, cube, chair, table, ...")
    asset_type: AssetType = Field(description="generated_3d for objects whose appearance matters "
                                              "(characters, furniture, vehicles); primitive for plain geometric shapes")
    primitive_fallback: PrimitiveShape
    color_rgb: Optional[list[float]] = Field(description="dominant colour as 3 floats in [0,1], or null")
    size_m: float = Field(description="real-world size of the largest dimension in metres (0.1-3)")
    rigging: bool = Field(description="true only for an articulated character that performs a kick")


class LRelationship(BaseModel):
    subject: str
    predicate: RelationType
    object: str
    distance_m: Optional[float] = Field(description="gap between objects in metres, or null for default")


class LAction(BaseModel):
    id: str = Field(description="unique id like 'a0', 'a1'")
    actor: str
    type: ActionType
    target: Optional[str] = Field(description="object id the action is directed at, or null")
    start_time: float
    end_time: float
    distance_m: Optional[float]
    angle_deg: Optional[float]
    height_m: Optional[float]
    count: Optional[int]
    description: Optional[str] = Field(description="custom actions only: the motion in plain words "
                                                   "(what moves, how, how far/high); null otherwise")


class LAudio(BaseModel):
    type: SoundType
    time: float
    source: Optional[str]
    linked_action: Optional[str] = Field(description="id of the action whose physical contact makes this sound")


class LDialogue(BaseModel):
    speaker: str
    text: str
    start_time: float


class PlannerOutput(BaseModel):
    scene_id: str = Field(description="short lower_snake_case slug")
    description: str
    duration_seconds: float
    objects: list[LObject]
    relationships: list[LRelationship]
    actions: list[LAction]
    audio_events: list[LAudio]
    dialogue: list[LDialogue]
    camera_preset: CameraPreset
    camera_move: Optional[CameraMove] = Field(description="camera move if the prompt asks for one "
                                                          "(e.g. 'the camera circles', 'zoom in'); null = automatic")
    camera_move_angle_deg: Optional[float] = Field(description="orbit sweep in degrees, or null")
    lighting: LightingPreset
    background_music: Optional[MusicMood] = Field(
        description="mood of a soft background music bed when the prompt suggests a story, play or "
                    "drama; null for plain static scenes")
    acceptance_criteria: list[str] = Field(description="checkable statements the final video must satisfy")


INSTRUCTIONS = f"""You are the Scene Planner of a text-to-3D-animation pipeline.
Convert the user's prompt into a structured scene specification. A deterministic
engine (Blender) will build and animate it, so you must ONLY use the supported vocabulary.

Supported actions: {', '.join(a.value for a in ActionType)}
  - move: translate actor (towards target if given, else by distance_m)
  - approach: actor walks/moves to just touch the target (target required)
  - rotate: spin about vertical axis by angle_deg
  - roll: rolling translation (balls); with target -> rolls until it touches the target
  - bounce: vertical bounces (count, height_m)
  - kick: actor strikes the target (target required). Contact happens at the midpoint
    of the kick action; the kicked object must then roll/move starting at that contact time.
  - orbit: actor travels a circular path around the target (target required), e.g. a car
    driving around a house; angle_deg = how far around (360 = full lap, negative = clockwise)
  - fly: actor takes off and climbs to height_m (default 3) while moving forward distance_m
  - move is also used for driving or walking in a straight line
  - custom: ANY other body motion (backflip, cartwheel, dance, wobble, zig-zag, hop on the spot...).
    Put the motion in plain words in description; a separate agent turns it into keyframes.
    Prefer a built-in action when one fits exactly.
Camera moves (camera_move): static, track (follow the action), pan (turn to follow), orbit
(circle the scene, camera_move_angle_deg), dolly_in / dolly_out (move closer / away), crane (rise up).
Use null unless the prompt mentions the camera or a cinematic move clearly helps.
Vehicles and characters automatically face their direction of travel.
Continuous sounds (engine, roll, whoosh, footstep) start at, and last for, their linked action.
Supported relationships (subject predicate object): {', '.join(r.value for r in RelationType)}
Supported sound types: {', '.join(s.value for s in SoundType)}
Coordinate frame: camera looks from the front; left_of/right_of are as seen by the camera.

Rules:
- 1 to 3 objects (never more than 5). Large objects (houses, barns) can be 3-6 m; set size_m realistically. Use only objects implied by the prompt; no ground/floor/sky objects.
- Times in seconds, 0 <= start < end <= duration_seconds. Default duration 6 s; up to 12 s for multi-stage scenes.
- Order actions causally (e.g. approach -> kick -> target rolls).
- Every physical contact that should be heard gets an audio event with linked_action set
  to the action id causing it (for a kick: the kick's id, time = kick midpoint).
- Give at least one relationship that places the objects relative to each other.
- Static scenes have no actions and may have no audio events.
- Dialogue only if the prompt implies speech.
- background_music: calm, playful, upbeat or dramatic when it fits the story; null otherwise.
- Never output code; only fill the schema.
"""


def to_scene_spec(p: PlannerOutput, prompt: str) -> SceneSpec:
    data = {
        "scene_id": re.sub(r"[^a-z0-9_\-]", "_", p.scene_id.lower())[:60] or "scene",
        "description": p.description,
        "prompt": prompt,
        "duration_seconds": p.duration_seconds,
        "fps": 24,
        "objects": [{
            "id": o.id, "description": o.description, "category": o.category,
            "asset_type": o.asset_type, "primitive_fallback": o.primitive_fallback,
            "color": o.color_rgb, "size_m": o.size_m, "rigging": o.rigging,
        } for o in p.objects],
        "relationships": [r.model_dump() for r in p.relationships],
        "actions": [a.model_dump() for a in p.actions],
        "audio_events": [a.model_dump() for a in p.audio_events],
        "dialogue": [d.model_dump() for d in p.dialogue],
        "camera": {"preset": p.camera_preset, "move": p.camera_move,
                   "move_angle_deg": p.camera_move_angle_deg},
        "environment": {"lighting": p.lighting},
        "background_music": p.background_music,
        "acceptance_criteria": p.acceptance_criteria,
    }
    return SceneSpec.model_validate(data)


class ScenePlannerAgent(Agent):
    name = "scene_planner"
    role = "Parse the prompt into a validated scene graph / scene specification"
    uses_llm = True
    allowed_tools = frozenset({"openai_structured", "billing_charge"})
    max_attempts = 1          # repair loop handled internally (bounded)
    timeout_s = 300

    def run(self, payload: dict) -> SceneSpec:
        prompt: str = payload["prompt"]
        model = pick_model(settings.PLANNER_MODEL_CANDIDATES)
        self.metric("model", model)
        messages = [{"role": "user", "content": f"Prompt: {prompt}"}]
        last_err = None
        usage_total = {"input_tokens": 0, "output_tokens": 0}
        for attempt in range(1, settings.MAX_PLANNER_ATTEMPTS + 1):
            self.tool("billing_charge", "planner_call", EST_COST["planner_call"],
                      {"model": model, "attempt": attempt})
            resp = self.tool("openai_structured", model, INSTRUCTIONS, messages, PlannerOutput)
            u = getattr(resp, "usage", None)
            if u:
                usage_total["input_tokens"] += u.input_tokens
                usage_total["output_tokens"] += u.output_tokens
            refusal = is_refusal(resp)
            if refusal:
                self.logger.log(self.name, "refusal", msg=refusal[:300])
                raise SafetyBlocked("planning", [], "model_refusal")
            parsed = resp.output_parsed
            raw = parsed.model_dump(mode="json") if parsed else None
            self.logger.log(self.name, "llm_output", attempt=attempt, raw=raw)
            try:
                if parsed is None:
                    raise ValueError("model returned no parsable output (refusal or empty)")
                spec = to_scene_spec(parsed, prompt)
                self.metric("attempts", attempt)
                self.metric("usage", usage_total)
                self.metric("raw_llm_output", raw)
                return spec
            except (ValidationError, ValueError) as e:
                last_err = str(e)[:1500]
                self.error(f"validation failed (attempt {attempt}): {last_err[:300]}")
                messages += [
                    {"role": "assistant", "content": json.dumps(raw)},
                    {"role": "user", "content": "Your specification failed validation:\n"
                     f"{last_err}\nReturn a corrected full specification."},
                ]
        raise RuntimeError(f"planner could not produce a valid spec: {last_err}")


def openai_structured(model: str, instructions: str, messages: list, schema):
    from src.utils.openai_client import client
    kwargs = dict(model=model, instructions=instructions, input=messages, text_format=schema)
    if model.startswith(("gpt-5", "o")):
        kwargs["reasoning"] = {"effort": "low"}
    return with_retries(lambda: client().responses.parse(**kwargs))
