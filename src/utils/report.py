"""Human-readable per-run evaluation report (Markdown) from run_summary.json."""
from __future__ import annotations

from pathlib import Path


def write_markdown_report(s: dict, path: Path) -> None:
    L = [f"# Evaluation report — `{s.get('scene_id')}`", "",
         f"- **Prompt:** {s.get('prompt')}",
         f"- **Output dir:** `{s.get('output_dir')}`",
         f"- **Total wall time:** {s.get('total_seconds')} s",
         f"- **Final MP4:** `{s.get('final_mp4')}`",
         f"- **Blender project:** `{s.get('blend')}`",
         f"- **Estimated OpenAI spend (cumulative ledger):** ${s.get('billing_ledger_est_total_usd')}",
         ]
    if s.get("aborted"):
        L.append(f"- **ABORTED:** {s['aborted']}")
    if s.get("safety_checks"):
        L += ["", "## Content guardrail", "", "| Stage | Method | Result | Categories |", "|---|---|---|---|"]
        for c in s["safety_checks"]:
            L.append(f"| {c.get('stage')} | {c.get('method')} | {'BLOCKED' if c.get('flagged', True) else 'ok'} | "
                     f"{', '.join(c.get('categories') or []) or '-'} |")
    L += ["", "## Agents", "", "| Agent | LLM? | Status | Time (s) | Fallbacks / errors |", "|---|---|---|---|---|"]
    for k, v in s.get("agents", {}).items():
        fb = "; ".join(v.get("fallbacks", []) + v.get("errors", []))[:200]
        L.append(f"| {k} | {v.get('uses_llm')} | {v['status']} | {v.get('duration_s')} | {fb} |")
    L += ["", "## Asset provenance", "", "| Object | Provenance | Level | Mesh |", "|---|---|---|---|"]
    for k, a in (s.get("assets") or {}).items():
        L.append(f"| {k} | {a.get('provenance')} | {a.get('level')} | `{Path(a['mesh_path']).name if a.get('mesh_path') else '-'}` |")
    if s.get("timeline_adjustments"):
        L += ["", "## Timeline adjustments (Animation Agent)", ""] + [f"- {x}" for x in s["timeline_adjustments"]]
    v = s.get("verification")
    if v:
        L += ["", "## Verification summary", "", "| Group | Passed | Status |", "|---|---|---|"]
        for g, r in v["summary"].items():
            L.append(f"| {g} | {r['passed']}/{r['total']} | {r['status']} |")
        for g, checks in v["groups"].items():
            if not checks:
                continue
            L += ["", f"### {g}", ""]
            for c in checks:
                mark = {True: "PASS", False: "FAIL", None: "INFO"}[c["passed"]]
                L.append(f"- **{mark}** `{c['check']}` — {c['detail'][:300]}")
    Path(path).write_text("\n".join(L) + "\n")
