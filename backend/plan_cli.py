"""Run the AI planner from the command line and save the result for the page (data/ai_latest.json).

    python plan_cli.py                 # Coldplay KL 2023 as the example event
    python plan_cli.py my_event.json   # a form: {"title", "date", "tickets", "gatesOpen", "showStart", "showEnd", "lastTrain", "weather"}

With GEMINI_API_KEY set (in backend/.env), Gemini proposes the cases and writes the briefing; without it the fixed
cases and a template briefing are used. The numbers always come from the simulation.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))


def load_env() -> None:
    env = HERE / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


EXAMPLE = {"title": "Coldplay, Music of the Spheres", "date": "2023-11-22", "tickets": 81812, "gatesOpen": "17:00",
           "showStart": "21:00", "showEnd": "23:00", "lastTrain": "01:00", "weather": "rain",
           "notes": "Bukit Jalil LRT extended to 1am; very limited parking"}


def main() -> None:
    load_env()
    from agent.pipeline import run_plan

    form = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")) if len(sys.argv) > 1 else EXAMPLE
    out = run_plan(form)
    path = HERE.parent / "data" / "ai_latest.json"
    path.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(out["briefing"])
    for r in out["results"]:
        w, wo = r["metrics"]["with"], r["metrics"]["without"]
        print(f"- {r['title']}: missed {wo['missed']:,} -> {w['missed']:,}, cleared {wo['cleared']} -> {w['cleared']}, Bukit Jalil {w['bjPeakPct']}%")
    print(f"wrote {path}" + ("" if out["gemini_steps"] else " (no Gemini key: fixed cases and a template briefing)"))


if __name__ == "__main__":
    main()
