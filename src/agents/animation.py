"""Agent 5 - Animation (deterministic tool agent, no LLM).

Converts the validated action list into a sampled per-frame timeline
(see ``motion.py``), enforces temporal ordering / causal consistency
(e.g. a kicked object must start moving at the contact frame) and exposes
the timed events that the Audio Agent synchronizes to.
"""
from __future__ import annotations

from src.agents.motion import build_timeline
from src.schemas.scene import SceneSpec
from src.utils.agent_base import Agent


class AnimationAgent(Agent):
    name = "animation"
    role = "Convert supported actions into keyframe timelines and timed interaction events"
    uses_llm = False
    allowed_tools = frozenset()
    max_attempts = 1
    timeout_s = 60

    def run(self, payload: dict):
        spec: SceneSpec = payload["spec"]
        tl = build_timeline(spec, payload["placements"], payload["dims"], payload.get("custom_motions"))
        for adj in tl.adjustments:
            self.logger.log(self.name, "adjustment", msg=adj)
        # temporal ordering sanity: actions of one actor must not overlap unless compatible
        by_actor: dict[str, list] = {}
        for a in spec.actions:
            by_actor.setdefault(a.actor, []).append(a)
        for actor, acts in by_actor.items():
            acts = sorted(acts, key=lambda a: a.start_time)
            for x, y in zip(acts, acts[1:]):
                if y.start_time < x.end_time - 1e-6:
                    self.logger.log(self.name, "overlap", msg=f"{actor}: {x.id} overlaps {y.id}")
        self.metric("n_frames", tl.n_frames)
        self.metric("n_events", len(tl.events))
        self.metric("sound_events", [e.__dict__ for e in tl.events if e.sound])
        return tl
