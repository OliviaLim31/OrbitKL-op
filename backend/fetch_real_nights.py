"""Download Rapid Rail ridership from data.gov.my and measure each event night in events.json.

Writes ../data/real_nights_bukit_jalil.json. Needs internet access the first time (about 30–60 MB a year, cached in ./cache).

    python fetch_real_nights.py            # every event in events.json
    python fetch_real_nights.py 2023-11-22 # one night
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from orbitkl_data import DATASET_PAGE, RAPIDRAIL_URL, load_ridership, measure_night, transfer_shares

HERE = Path(__file__).resolve().parent
OUT = HERE.parent / "data" / "real_nights_bukit_jalil.json"


def main() -> None:
    events = json.loads((HERE / "events.json").read_text(encoding="utf-8"))
    if len(sys.argv) > 1:
        events = [e for e in events if e["date"] in sys.argv[1:]]
    nights, by_year = [], {}
    for ev in events:
        year = int(ev["date"][:4])
        if year not in by_year:
            by_year[year] = load_ridership(year, HERE / "cache")
        d = by_year[year]
        night = measure_night(d, ev["date"])
        night["transfer"] = transfer_shares(d, ev["date"])
        bj = next(s for s in night["stations"] if s["code"] == "SP17")["extra_trips"]
        nights.append({
            "event": f"{ev['title']}, {ev['date']}",
            "date": ev["date"], "weekday": night["weekday"],
            "attendance": ev["tickets"], "attendance_note": ev["tickets_note"],
            "end_note": ev["times_note"], "weather_note": ev.get("weather_note"),
            "rail_exits": night["rail_exits"], "rail_share": round(night["rail_exits"] / ev["tickets"], 3),
            "stations": night["stations"], "transfer": night["transfer"],
            "dataset": RAPIDRAIL_URL.format(year=year), "sources": ev["sources"],
        })
        t = night["transfer"]["shares"]
        print(f"{ev['date']} {ev['title']}: {night['rail_exits']:,} extra rail trips, Bukit Jalil +{bj:,}; transfer shares {t}")

    if len(sys.argv) > 1 and OUT.exists():  # keep the other nights already in the file
        old = json.loads(OUT.read_text(encoding="utf-8")).get("nights", [])
        keep = {n["date"] for n in nights}
        nights = [n for n in old if n["date"] not in keep] + nights
    OUT.write_text(json.dumps({
        "about": "Real nights at TM Stadium Nasional, Bukit Jalil, measured from data.gov.my Rapid Rail daily origin-destination "
                 "ridership: trips starting at each nearby station that day (not ending at Bukit Jalil, aggregate rows left out) "
                 "against the median of the 28 days around it. Written by backend/fetch_real_nights.py.",
        "dataset_page": DATASET_PAGE,
        "nights": sorted(nights, key=lambda n: n["date"], reverse=True),
    }, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
