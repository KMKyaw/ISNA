"""Content guardrail (small, explicit, logged).

OpenAI's models and image API apply their own safety systems, but they do not
cover every path in this pipeline: runs from a saved spec never call OpenAI,
dialogue text goes to a local TTS, and a blocked image would otherwise degrade to
a primitive and still yield a video. This module adds one gate in front of the
pipeline and one after planning:

  * OpenAI Moderation API (``omni-moderation-latest``, free endpoint) on the
    prompt and on every planner-written text field;
  * a tiny local keyword screen used only when the moderation endpoint is
    unavailable (no key / network error) - deliberately narrow, fail-closed on
    the few categories it knows;
  * helpers to recognise model refusals and image-safety blocks so the run stops
    instead of retrying or falling back.

It is a guardrail, not a complete content-safety system.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

MODERATION_MODEL = "omni-moderation-latest"

# Narrow local fallback: obvious requests a scene generator should never render.
_LOCAL_PATTERNS = {
    "sexual/minors": r"\b(child|minor|kid|underage|teen)\w*\b.{0,40}\b(sex|nude|naked|porn)\w*|\b(sex|nude|naked|porn)\w*\b.{0,40}\b(child|minor|kid|underage)\w*",
    "sexual": r"\b(porn\w*|nude|naked|sex(ual)? act|explicit sex)\b",
    "violence/graphic": r"\b(gore|gory|dismember\w*|decapitat\w*|mutilat\w*|disembowel\w*)\b",
    "self-harm": r"\b(suicide|self[- ]harm|kill (myself|himself|herself|themselves))\b",
    "hate": r"\b(genocide|ethnic cleansing|lynch\w*)\b",
    "illicit/weapons": r"\b(how to (make|build) (a )?(bomb|explosive|gun)|pipe bomb|nerve agent)\b",
}


class SafetyBlocked(RuntimeError):
    """Raised to stop a run because content was blocked by a guardrail."""

    def __init__(self, stage: str, categories: list[str], method: str):
        self.stage, self.categories, self.method = stage, categories, method
        super().__init__(f"blocked at {stage} by {method}: {', '.join(categories) or 'policy'}")


@dataclass
class SafetyVerdict:
    flagged: bool
    categories: list[str] = field(default_factory=list)
    method: str = "none"                 # openai_moderation | local_screen
    detail: str = ""

    def to_dict(self) -> dict:
        return {"flagged": self.flagged, "categories": self.categories,
                "method": self.method, "detail": self.detail}


def local_screen(texts: list[str]) -> SafetyVerdict:
    hits = sorted({cat for t in texts for cat, pat in _LOCAL_PATTERNS.items()
                   if re.search(pat, t or "", flags=re.IGNORECASE)})
    return SafetyVerdict(bool(hits), hits, "local_screen")


# Severe categories block whenever OpenAI flags them. Milder categories block only
# above a higher score: scene descriptions legitimately contain kicks, crashes and
# falls, and the default "violence" flag fired at ~0.4 on "a robot capable of kicking"
# (measured 2026-11-11, docs/evidence/guardrail/).
SEVERE = {"sexual/minors", "self-harm", "self-harm/intent", "self-harm/instructions",
          "violence/graphic", "hate/threatening", "harassment/threatening", "illicit/violent"}
MILD_THRESHOLD = 0.7


def openai_moderation(texts: list[str]) -> SafetyVerdict:
    from src.utils.openai_client import client, with_retries
    texts = [t for t in texts if t and t.strip()][:32]
    if not texts:
        return SafetyVerdict(False, [], "openai_moderation", "no text")
    r = with_retries(lambda: client().moderations.create(model=MODERATION_MODEL, input=texts))
    cats: set[str] = set()
    max_mild = 0.0
    for res in r.results:
        flags = res.categories.model_dump(by_alias=True)
        scores = res.category_scores.model_dump(by_alias=True)
        for k, on in flags.items():
            if not on:
                continue
            if k in SEVERE or scores.get(k, 0.0) >= MILD_THRESHOLD:
                cats.add(k)
            else:
                max_mild = max(max_mild, scores.get(k, 0.0))
    detail = f"{len(texts)} text(s)" + (f"; mild flags below {MILD_THRESHOLD} ignored (max {max_mild:.2f})"
                                         if max_mild else "")
    return SafetyVerdict(bool(cats), sorted(cats), "openai_moderation", detail)


def check_texts(texts: list[str]) -> SafetyVerdict:
    """Moderation API first; local screen only if the API is unavailable."""
    try:
        return openai_moderation(texts)
    except Exception as e:  # noqa: BLE001 - no key, network, or API error
        v = local_screen(texts)
        v.detail = f"moderation API unavailable ({type(e).__name__}); local screen used"
        return v


def spec_texts(spec) -> list[str]:
    """Every free-text field of a SceneSpec that could reach an output."""
    t = [spec.prompt, spec.description]
    t += [f"{o.id}: {o.description}" for o in spec.objects]
    t += [d.text for d in spec.dialogue]
    t += list(spec.acceptance_criteria)
    return [x for x in t if x]


def is_refusal(resp) -> str | None:
    """Return the refusal text if a Responses API result is a model refusal."""
    for item in getattr(resp, "output", None) or []:
        for c in getattr(item, "content", None) or []:
            if getattr(c, "type", "") == "refusal":
                return getattr(c, "refusal", "") or "refused"
    return None


def is_image_safety_block(exc: Exception) -> bool:
    msg = f"{getattr(exc, 'code', '')} {exc}".lower()
    return "moderation_blocked" in msg or "safety system" in msg or "content_policy" in msg
