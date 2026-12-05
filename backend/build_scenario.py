"""Build the scenario the Control Centre loads (../data/scenario.json) from a measured night.

    python build_scenario.py             # Coldplay, 22 Nov 2023
    python build_scenario.py 2023-03-04  # another night in real_nights_bukit_jalil.json

Measured: the LRT share, the Bukit Jalil / Sri Petaling split and the everyday riders (data.gov.my), and, once
fetch_real_nights.py has run, the transfer shares. Published: tickets, times and car park lots. Everything else comes
from scenario_base.json and is marked there as an estimate.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from orbitkl_data import build_scenario

HERE = Path(__file__).resolve().parent
DATA = HERE.parent / "data"


def main() -> None:
    date = sys.argv[1] if len(sys.argv) > 1 else "2023-11-22"
    nights = json.loads((DATA / "real_nights_bukit_jalil.json").read_text(encoding="utf-8"))["nights"]
    events = json.loads((HERE / "events.json").read_text(encoding="utf-8"))
    base = json.loads((HERE / "scenario_base.json").read_text(encoding="utf-8"))
    night = next(n for n in nights if n["date"] == date)
    event = next(e for e in events if e["date"] == date)
    scenario = build_scenario(night, event, base)
    out = DATA / "scenario.json"
    out.write_text(json.dumps(scenario, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {out}: {scenario['_generated']['event']}, LRT share {scenario['modeShare']['LRT']}, "
          f"split {scenario['lrtSplit']['without']}, transfer {'measured' if 'lrtTransfer' in scenario['_generated']['from_data_gov_my'] else 'estimated'}")


if __name__ == "__main__":
    main()
