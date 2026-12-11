"""Central orchestrator: specification -> harness -> verification -> control.

Coordinates the seven agents over a shared, validated SceneSpec. Control
mechanisms: explicit billable-call authorization, a persisted budget, per-run
image cap, Kaggle submission cap, per-agent timeouts/attempt limits, tool
allow-lists, and a fallback ladder whose every use is recorded.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from config import settings
from src.agents.animation import AnimationAgent
from src.agents.asset_generation import AssetGenerationAgent, openai_image
from src.agents.audio import AudioAgent, mux, synth, synth_music, tts_say, write_wav
from src.agents.motion_coder import MotionCoderAgent, claude_codegen, sandbox_run
from src.utils.claude_client import ClaudeGate
from src.agents.reconstruction import ReconstructionAgent
from src.agents.rigging import run_rig_job
from src.agents.scene_builder import SceneBuilderAgent, load_learned_rig, mesh_dims, run_blender
from src.agents.scene_planner import ScenePlannerAgent, openai_structured
from src.agents.verification import VerificationAgent, decode_audio, ffprobe, vlm_judge
from src.cloud.kaggle_runner import KaggleRunner
from src.schemas.scene import SceneSpec
from src.utils.agent_base import RunLogger
from src.utils.openai_client import BillingGate
from src.utils.safety import check_texts, spec_texts


class Orchestrator:
    def __init__(self, allow_billable: bool = False, allow_kaggle: bool = True,
                 budget_usd: float = 2.0, max_images: int = 8, semantic_judge: bool = False,
                 render_animation: bool = True, allow_claude: bool = False, camera_agent: bool = False):
        self.allow_claude = allow_claude
        self.camera_agent = camera_agent and allow_claude
        self.allow_billable = allow_billable
        self.allow_kaggle = allow_kaggle
        self.gate = BillingGate(allow_billable, budget_usd, max_images)
        self.semantic_judge = semantic_judge and allow_billable
        self.render_animation = render_animation

    def run(self, prompt: str | None = None, spec_path: str | None = None,
            run_name: str | None = None) -> dict:
        t_start = time.time()
        stamp = time.strftime("%Y%m%d-%H%M%S")
        out = settings.OUTPUTS / f"{stamp}_{run_name or 'run'}"
        out.mkdir(parents=True, exist_ok=True)
        lg = RunLogger(out / "run_log.jsonl")
        status: dict[str, dict] = {}
        timings: dict[str, float] = {}
        fallback_levels: list[str] = []

        def record(res):
            status[res.agent] = {"status": res.status, "fallbacks": res.fallbacks,
                                 "errors": res.errors, "duration_s": res.duration_s,
                                 "uses_llm": None, "metrics": res.metrics}
            timings[res.agent] = res.duration_s
            (out / f"agent_{res.agent}.json").write_text(json.dumps(res.to_dict(), indent=2, default=str))

        safety: list[dict] = []

        def gate(stage: str, texts: list[str]) -> str | None:
            v = check_texts(texts)
            rec = {"stage": stage, **v.to_dict()}
            safety.append(rec)
            lg.log("guardrail", "check", status="flagged" if v.flagged else "ok", **rec)
            return None if not v.flagged else (
                f"blocked by content guardrail at {stage} ({v.method}: {', '.join(v.categories)})")

        def finish(spec_, aborted_):
            return self._finish(out, prompt or (spec_.prompt if spec_ else None), spec_, status,
                                timings, t_start, aborted=aborted_, safety=safety)

        # 0. input guardrail ------------------------------------------------------
        if prompt:
            blocked = gate("input_prompt", [prompt])
            if blocked:
                return finish(None, blocked)

        # 1. planning --------------------------------------------------------
        if spec_path:
            spec = SceneSpec.model_validate_json(Path(spec_path).read_text())
            lg.log("orchestrator", "spec_loaded", msg=spec_path)
            status["scene_planner"] = {"status": "skipped", "fallbacks": [f"spec loaded from {spec_path}"],
                                       "errors": [], "duration_s": 0}
        else:
            planner = ScenePlannerAgent(lg, {"openai_structured": openai_structured,
                                             "billing_charge": self.gate.charge})
            res = planner.execute({"prompt": prompt})
            record(res)
            if res.status == "blocked":
                safety.append({"stage": "planning", **res.metrics.get("safety", {})})
                return finish(None, "blocked: the planner model refused the prompt")
            if res.status == "failed":
                return finish(None, "planning failed")
            spec = res.output
        (out / "scene_spec.json").write_text(spec.model_dump_json(indent=2))

        # 1b. output guardrail on every planner-written (or loaded) text field ----
        blocked = gate("scene_spec_text", spec_texts(spec))
        if blocked:
            return finish(spec, blocked)

        # 2. asset images ------------------------------------------------------
        ag = AssetGenerationAgent(lg, {"openai_image": openai_image, "billing_charge": self.gate.charge})
        res = ag.execute({"spec": spec, "allow_api": self.allow_billable,
                          "max_new_images": self.gate.max_images})
        record(res)
        if res.status == "blocked":
            safety.append({"stage": "image_generation", **res.metrics.get("safety", {})})
            return finish(spec, "blocked by OpenAI image safety system; no fallback geometry substituted")
        images = res.output or {}

        # 3. reconstruction ----------------------------------------------------
        recon = {}
        if images:
            kr = KaggleRunner()
            ra = ReconstructionAgent(lg, {
                "kaggle_check": kr.check_access,
                "kaggle_run_job": lambda items: kr.run_job(
                    items, settings.MESHES_DIR / "kaggle_jobs",
                    log=lambda m: lg.log("reconstruction", "kaggle", msg=m)),
                "kaggle_rig_job": lambda items: run_rig_job(
                    items, log=lambda m: lg.log("reconstruction", "kaggle_rig", msg=str(m)))})
            res = ra.execute({"images": images, "allow_kaggle": self.allow_kaggle,
                              "categories": {o.id: o.category for o in spec.objects},
                              "rig_objects": [o.id for o in spec.objects if o.rigging]})
            record(res)
            recon = res.output or {}
        assets = {}
        for o in spec.objects:
            a = {}
            if o.id in images:
                a.update(image=images[o.id]["image"], image_cache=images[o.id].get("cache"))
            if o.id in recon:
                a.update(recon[o.id])
                fallback_levels.append(f"{o.id}: {recon[o.id]['level']}")
            elif o.asset_type.value == "generated_3d":
                a["provenance"] = "procedural_primitive"
                a["level"] = "L4_procedural_primitive"
                fallback_levels.append(f"{o.id}: L4_procedural_primitive")
            else:
                a["provenance"] = "procedural_primitive"
                a["level"] = "planner_requested_primitive"
            assets[o.id] = a
        (out / "assets.json").write_text(json.dumps(assets, indent=2, default=str))

        # 4. layout ------------------------------------------------------------
        tools_sb = {"measure_mesh": mesh_dims, "run_blender": run_blender,
                    "load_learned_rig": load_learned_rig}
        sb = SceneBuilderAgent(lg, tools_sb)
        res = sb.execute({"stage": "layout", "spec": spec, "assets": assets})
        record(res)
        if res.status == "failed":
            return finish(spec, "layout failed")
        lay = res.output
        (out / "layout.json").write_text(json.dumps(
            {k: {"position": v.position, "dims": v.dims, "notes": v.notes, "support": v.support}
             for k, v in lay["placements"].items()}, indent=2))

        # 5a. LLM-written motions for custom actions (sandboxed) ---------------
        custom = {}
        if any(a.type.value == "custom" for a in spec.actions):
            cg = ClaudeGate("motion_coder", run_cap_usd=0.50)
            mc = MotionCoderAgent(lg, {"codegen": lambda msgs: claude_codegen(cg, msgs), "sandbox_run": sandbox_run})
            res = mc.execute({"spec": spec, "out_dir": out, "allow_api": self.allow_claude,
                              "ctx": self._motion_ctx(spec, lay)})
            record(res)
            custom = res.output or {}

        # 5. animation ---------------------------------------------------------
        an = AnimationAgent(lg)
        res = an.execute({"spec": spec, "placements": lay["placements"], "dims": lay["dims"],
                          "custom_motions": custom})
        record(res)
        if res.status == "failed":
            return finish(spec, "animation failed")
        tl = res.output

        # 6. audio -------------------------------------------------------------
        au = AudioAgent(lg, {"synth_sfx": synth, "synth_music": synth_music, "tts_local": tts_say,
                             "write_wav": write_wav,
                             "ffmpeg_mux": mux})
        res = au.execute({"spec": spec, "timeline": tl, "out_dir": out})
        record(res)
        audio = res.output or {}

        # 6a. camera agent (Claude) chooses preset + move; automatic camera on failure
        if self.camera_agent:
            from src.agents.camera_agent import RUN_CAP_USD, CameraAgent
            ca = CameraAgent(lg, ClaudeGate("camera_agent", run_cap_usd=RUN_CAP_USD), spec, tl, lay["dims"], out)
            res = ca.execute(None)
            record(res)
            if res.status == "success" and res.output:
                c = res.output
                spec = spec.model_copy(update={"camera": spec.camera.model_copy(update={
                    "preset": c["preset"], "move": c["move"], "move_angle_deg": c["move_angle_deg"]})})
                spec = SceneSpec.model_validate(spec.model_dump(mode="json"))
                (out / "scene_spec.json").write_text(spec.model_dump_json(indent=2))
            else:
                lg.log("camera_agent", "fallback", fallback="camera agent failed; automatic camera used")

        # 7. build + render in Blender ----------------------------------------
        plan = sb.build_plan(spec, lay, tl, out, audio.get("wav"), self.render_animation)
        plan_path = out / "build_plan.json"
        plan_path.write_text(json.dumps(plan, indent=1))
        sb2 = SceneBuilderAgent(lg, tools_sb)
        sb2.name = "scene_builder_render"
        res = sb2.execute({"stage": "render", "plan_path": plan_path})
        record(res)
        breport = res.output
        mp4 = None
        if res.status != "failed" and self.render_animation and audio.get("wav"):
            try:
                au.tool("ffmpeg_mux", Path(plan["outputs"]["frames_dir"]), Path(audio["wav"]),
                        spec.fps, spec.n_frames / spec.fps, out / "final.mp4")
                mp4 = out / "final.mp4"
            except Exception as e:  # noqa: BLE001
                lg.log("audio", "error", error=f"mux failed: {e}")

        # 8. verification ------------------------------------------------------
        va = VerificationAgent(lg, {"ffprobe": ffprobe, "decode_audio": decode_audio,
                                    "vlm_judge": lambda s, m, ev=None: vlm_judge(s, m, self.gate, ev)})
        res = va.execute({"spec": spec, "blender_report": breport, "plan": plan,
                          "timeline": json.loads(json.dumps(plan["timeline"])),
                          "audio": audio, "assets": assets, "mp4": str(mp4) if mp4 else None,
                          "agent_status": {k: v for k, v in status.items()},
                          "semantic_judge": self.semantic_judge})
        record(res)
        verification = res.output
        return self._finish(out, prompt or spec.prompt, spec, status, timings, t_start,
                            verification=verification, assets=assets, mp4=mp4,
                            fallback_levels=fallback_levels, breport=breport, audio=audio, timeline=tl,
                            safety=safety)

    @staticmethod
    def _motion_ctx(spec, lay) -> dict:
        import math
        ctx = {}
        for a in spec.actions:
            if a.type.value != "custom":
                continue
            dx, dy, dz = lay["dims"][a.actor]
            o = spec.obj(a.actor)
            c = {"size_m": round(max(dx, dy, dz), 3), "height_m": round(dz, 3), "width_m": round(max(dx, dy), 3),
                 "duration_s": round(a.end_time - a.start_time, 3), "target_distance_m": 0.0, "target_bearing_deg": 0.0}
            if a.target:
                pa, pt = lay["placements"][a.actor].position, lay["placements"][a.target].position
                vx, vy = pt[0] - pa[0], pt[1] - pa[1]
                # the motion frame is turned to face the target, so its bearing is 0 by construction
                da, dt = lay["dims"][a.actor], lay["dims"][a.target]
                gap = math.hypot(vx, vy) - max(da[0], da[1]) / 2 - max(dt[0], dt[1]) / 2
                c["target_distance_m"] = round(max(0.0, gap), 3)     # free space to the target's surface
                c["target_bearing_deg"] = 0.0
            ctx[a.id] = c
        return ctx

    def _finish(self, out: Path, prompt, spec, status, timings, t_start, aborted=None,
                verification=None, assets=None, mp4=None, fallback_levels=None, breport=None,
                audio=None, timeline=None, safety=None) -> dict:
        llm_agents = {"scene_planner": True, "motion_coder": True, "camera_agent": True, "asset_generation": False, "reconstruction": False,
                      "scene_builder": False, "scene_builder_render": False, "animation": False,
                      "audio": False, "verification": bool(verification and any(
                          c.get("judged_by") for c in verification["groups"].get("semantic", [])))}
        for k in status:
            status[k]["uses_llm"] = llm_agents.get(k)
        ledger = settings.OUTPUTS / "billing_ledger.json"
        summary = {
            "prompt": prompt, "output_dir": str(out), "aborted": aborted,
            "safety_checks": safety or [],
            "scene_id": spec.scene_id if spec else None,
            "total_seconds": round(time.time() - t_start, 1),
            "agents": status, "timings_s": timings,
            "fallback_levels": fallback_levels or [],
            "assets": assets, "final_mp4": str(mp4) if mp4 else None,
            "blend": str(out / f"{spec.scene_id}.blend") if spec else None,
            "verification": verification,
            "timeline_adjustments": timeline.adjustments if timeline else [],
            "billing_ledger_est_total_usd": json.loads(ledger.read_text())["est_total_usd"] if ledger.exists() else 0,
            "blender_render_seconds": (breport or {}).get("render_seconds"),
        }
        (out / "run_summary.json").write_text(json.dumps(summary, indent=2, default=str))
        from src.utils.report import write_markdown_report
        write_markdown_report(summary, out / "evaluation_report.md")
        return summary
