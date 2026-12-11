"""Structured scene specification — the single source of truth shared by all agents.

Design notes
------------
* Only a closed vocabulary of actions / relationships / sound types is accepted.
  Anything else is rejected at validation time, so no free-form or executable
  content can reach Blender.
* Coordinates: Blender convention, Z up. The default camera looks along +Y, so
  "left" = -X, "right" = +X, "in front of" = -Y (towards camera), "behind" = +Y.
* Positions supplied by the planner are *hints*; the Scene Builder's
  deterministic layout solver derives final positions from relationships.
"""
from __future__ import annotations

import re
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field, field_validator, model_validator

ID_RE = re.compile(r"^[a-z][a-z0-9_]{0,31}$")

MAX_OBJECTS = 5          # schema hard limit (MVP targets 1-3)
MAX_ACTIONS = 12
MAX_AUDIO_EVENTS = 16


class ActionType(str, Enum):
    move = "move"
    approach = "approach"
    rotate = "rotate"
    roll = "roll"
    bounce = "bounce"
    kick = "kick"
    orbit = "orbit"      # travel a circular path around a target (e.g. drive around a house)
    fly = "fly"          # take off: climb to height_m while moving forward distance_m
    custom = "custom"    # free-form motion described in words; an LLM writes a sandboxed
                         # motion function whose sampled output (data, not code) is keyframed


class RelationType(str, Enum):
    left_of = "left_of"
    right_of = "right_of"
    near = "near"
    in_front_of = "in_front_of"
    behind = "behind"
    on = "on"
    beside = "beside"


class AssetType(str, Enum):
    generated_3d = "generated_3d"   # OpenAI image -> TripoSR mesh
    primitive = "primitive"         # procedural Blender geometry


class PrimitiveShape(str, Enum):
    cube = "cube"
    sphere = "sphere"
    cylinder = "cylinder"
    cone = "cone"
    capsule = "capsule"


class SoundType(str, Enum):
    impact = "impact"
    bounce = "bounce"
    thud = "thud"
    whoosh = "whoosh"
    footstep = "footstep"
    roll = "roll"
    engine = "engine"    # continuous; lasts as long as the linked action


class CameraPreset(str, Enum):
    front = "front"
    three_quarter = "three_quarter"
    side = "side"
    top = "top"


class CameraMove(str, Enum):
    static = "static"        # fixed camera framing the whole motion envelope
    track = "track"          # camera translates with the action centroid
    pan = "pan"              # camera stays put and turns to follow the action
    orbit = "orbit"          # camera circles the scene by move_angle_deg
    dolly_in = "dolly_in"    # camera moves towards the scene
    dolly_out = "dolly_out"  # camera moves away from the scene
    crane = "crane"          # camera rises from a low to a high viewpoint


class MusicMood(str, Enum):
    calm = "calm"
    playful = "playful"
    upbeat = "upbeat"
    dramatic = "dramatic"


class LightingPreset(str, Enum):
    studio = "studio"
    day = "day"
    sunset = "sunset"


class SceneObject(BaseModel):
    id: str = Field(description="lower_snake_case identifier, unique in scene")
    description: str = Field(min_length=2, max_length=200)
    category: str = Field(default="object", max_length=40,
                          description="coarse class, e.g. robot, ball, chair")
    asset_type: AssetType = AssetType.generated_3d
    primitive_fallback: PrimitiveShape = PrimitiveShape.cube
    color: Optional[tuple[float, float, float]] = Field(
        default=None, description="RGB 0-1, used for primitives / fallback")
    size_m: float = Field(default=1.0, ge=0.05, le=10.0,
                          description="target size of the largest dimension (m)")
    position: Optional[tuple[float, float, float]] = None
    rotation_z_deg: float = Field(default=0.0, ge=-360, le=360)
    rigging: bool = Field(default=False,
                          description="request procedural skeletal rig (experimental)")

    @field_validator("id")
    @classmethod
    def _id_ok(cls, v: str) -> str:
        if not ID_RE.match(v):
            raise ValueError(f"invalid object id {v!r}; use lower_snake_case")
        return v

    @field_validator("color")
    @classmethod
    def _color_ok(cls, v):
        if v is not None and not all(0.0 <= c <= 1.0 for c in v):
            raise ValueError("color components must be in [0,1]")
        return v


class Relationship(BaseModel):
    subject: str
    predicate: RelationType
    object: str
    distance_m: Optional[float] = Field(default=None, ge=0.0, le=20.0,
                                        description="optional gap between bounding boxes")


class Action(BaseModel):
    id: str = ""
    actor: str
    type: ActionType
    target: Optional[str] = None
    start_time: float = Field(ge=0.0)
    end_time: float = Field(gt=0.0)
    # Typed, bounded parameters only (no free-form dict).
    direction: Optional[tuple[float, float]] = Field(
        default=None, description="XY direction for move/roll")
    distance_m: Optional[float] = Field(default=None, ge=0.0, le=20.0)
    angle_deg: Optional[float] = Field(default=None, ge=-1440, le=1440)
    height_m: Optional[float] = Field(default=None, ge=0.0, le=10.0)
    count: Optional[int] = Field(default=None, ge=1, le=8, description="bounces")
    description: Optional[str] = Field(default=None, max_length=200,
                                       description="custom actions only: the motion in words")

    @model_validator(mode="after")
    def _check(self):
        if self.end_time <= self.start_time:
            raise ValueError(f"action {self.id or self.type}: end_time must exceed start_time")
        if self.type in (ActionType.approach, ActionType.kick, ActionType.orbit) and not self.target:
            raise ValueError(f"action '{self.type.value}' requires a target")
        if self.type == ActionType.custom and not (self.description or "").strip():
            raise ValueError("action 'custom' requires a description of the motion")
        if self.target is not None and self.target == self.actor:
            raise ValueError("action target cannot equal actor")
        return self


class AudioEvent(BaseModel):
    id: str = ""
    type: SoundType
    time: float = Field(ge=0.0, description="planner's intended time (s)")
    source: Optional[str] = Field(default=None, description="object id emitting the sound")
    linked_action: Optional[str] = Field(
        default=None, description="action id whose animation event anchors this sound")
    volume: float = Field(default=0.8, ge=0.0, le=1.0)


class DialogueLine(BaseModel):
    speaker: str
    text: str = Field(min_length=1, max_length=200)
    start_time: float = Field(ge=0.0)


class CameraSpec(BaseModel):
    preset: CameraPreset = CameraPreset.three_quarter
    look_at: Optional[str] = Field(default=None, description="object id or None = scene centre")
    distance_m: Optional[float] = Field(default=None, ge=1.0, le=50.0)
    follow: bool = Field(default=False, description="slowly track the look_at object")
    move: Optional[CameraMove] = Field(default=None,
                                       description="camera move; None = automatic static/track choice")
    move_angle_deg: Optional[float] = Field(default=None, ge=-360, le=360,
                                            description="orbit sweep (default 90)")


class EnvironmentSpec(BaseModel):
    lighting: LightingPreset = LightingPreset.studio
    ground_color: tuple[float, float, float] = (0.55, 0.6, 0.55)
    background_color: tuple[float, float, float] = (0.7, 0.8, 0.95)


class SceneSpec(BaseModel):
    scene_id: str
    description: str = Field(min_length=1, max_length=500)
    prompt: str = ""
    duration_seconds: float = Field(default=6.0, ge=1.0, le=20.0)
    fps: int = Field(default=24)
    resolution: tuple[int, int] = (640, 480)
    objects: list[SceneObject] = Field(min_length=1, max_length=MAX_OBJECTS)
    relationships: list[Relationship] = Field(default_factory=list, max_length=12)
    actions: list[Action] = Field(default_factory=list, max_length=MAX_ACTIONS)
    audio_events: list[AudioEvent] = Field(default_factory=list, max_length=MAX_AUDIO_EVENTS)
    dialogue: list[DialogueLine] = Field(default_factory=list, max_length=6)
    camera: CameraSpec = Field(default_factory=CameraSpec)
    environment: EnvironmentSpec = Field(default_factory=EnvironmentSpec)
    acceptance_criteria: list[str] = Field(default_factory=list, max_length=12)
    background_music: Optional[MusicMood] = Field(
        default=None, description="optional procedural background music bed (proposal: optional)")
    music_volume: float = Field(default=0.22, ge=0.0, le=0.6)

    @field_validator("scene_id")
    @classmethod
    def _sid(cls, v: str) -> str:
        if not re.match(r"^[a-z0-9][a-z0-9_\-]{0,63}$", v):
            raise ValueError("scene_id must be lower-case slug")
        return v

    @field_validator("fps")
    @classmethod
    def _fps(cls, v: int) -> int:
        if v not in (12, 24, 25, 30):
            raise ValueError("fps must be one of 12, 24, 25, 30")
        return v

    @model_validator(mode="after")
    def _cross_refs(self):
        ids = [o.id for o in self.objects]
        if len(set(ids)) != len(ids):
            raise ValueError(f"duplicate object ids: {ids}")
        idset = set(ids)
        for r in self.relationships:
            for ref in (r.subject, r.object):
                if ref not in idset:
                    raise ValueError(f"relationship references unknown object {ref!r}")
            if r.subject == r.object:
                raise ValueError("relationship subject and object must differ")
        # assign action ids deterministically
        seen = set()
        for i, a in enumerate(self.actions):
            if not a.id:
                a.id = f"a{i}_{a.actor}_{a.type.value}"
            if a.id in seen:
                raise ValueError(f"duplicate action id {a.id}")
            seen.add(a.id)
            if a.actor not in idset:
                raise ValueError(f"action {a.id} actor {a.actor!r} unknown")
            if a.target is not None and a.target not in idset:
                raise ValueError(f"action {a.id} target {a.target!r} unknown")
            if a.end_time > self.duration_seconds + 1e-6:
                raise ValueError(f"action {a.id} ends after scene duration")
        for i, e in enumerate(self.audio_events):
            if not e.id:
                e.id = f"s{i}_{e.type.value}"
            if e.time > self.duration_seconds:
                raise ValueError(f"audio event {e.id} after scene end")
            if e.source is not None and e.source not in idset:
                raise ValueError(f"audio event {e.id} source {e.source!r} unknown")
            if e.linked_action is not None and e.linked_action not in seen:
                raise ValueError(f"audio event {e.id} links unknown action {e.linked_action!r}")
        for d in self.dialogue:
            if d.speaker not in idset:
                raise ValueError(f"dialogue speaker {d.speaker!r} unknown")
        if self.camera.look_at is not None and self.camera.look_at not in idset:
            raise ValueError(f"camera look_at {self.camera.look_at!r} unknown")
        return self

    @property
    def n_frames(self) -> int:
        return int(round(self.duration_seconds * self.fps))

    def t2f(self, t: float) -> int:
        """Scene time (s) -> 1-based Blender frame number."""
        return 1 + int(round(t * self.fps))

    def obj(self, oid: str) -> SceneObject:
        for o in self.objects:
            if o.id == oid:
                return o
        raise KeyError(oid)
