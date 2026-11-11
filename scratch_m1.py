import json, sys, time
from pathlib import Path
from config import settings
from src.schemas.scene import SceneSpec
from src.utils.agent_base import RunLogger
from src.agents.scene_builder import SceneBuilderAgent, mesh_dims, run_blender
from src.agents.animation import AnimationAgent
from src.agents.audio import AudioAgent, synth, tts_say, write_wav, mux
spec = SceneSpec.model_validate_json(Path(sys.argv[1]).read_text())
out = settings.OUTPUTS / ("m1_" + spec.scene_id); out.mkdir(parents=True, exist_ok=True)
lg = RunLogger(out / "run_log.jsonl")
sb = SceneBuilderAgent(lg, {"measure_mesh": mesh_dims, "run_blender": run_blender})
lay = sb.execute({"stage": "layout", "spec": spec, "assets": {}}).output
print({k: (v.position, v.dims) for k, v in lay["placements"].items()})
tl = AnimationAgent(lg).execute({"spec": spec, "placements": lay["placements"], "dims": lay["dims"]}).output
au = AudioAgent(lg, {"synth_sfx": synth, "tts_local": tts_say, "write_wav": write_wav, "ffmpeg_mux": mux}).execute({"spec": spec, "timeline": tl, "out_dir": out}).output
print(au["events"])
plan = sb.build_plan(spec, lay, tl, out, au["wav"])
(out / "build_plan.json").write_text(json.dumps(plan, indent=1))
sb2 = SceneBuilderAgent(lg, {"measure_mesh": mesh_dims, "run_blender": run_blender})
r = sb2.execute({"stage": "render", "plan_path": out / "build_plan.json"})
print(r.status, r.errors)
print(mux(out / "frames", Path(au["wav"]), spec.fps, spec.n_frames / spec.fps, out / "final.mp4"))
