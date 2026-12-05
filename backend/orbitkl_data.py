"""OrbitKL backend: turn data.gov.my Rapid Rail ridership into the numbers the Control Centre replays.

The measurement follows the method in the teammate's OrbitKL backend (terryong31/orbit-kl, app/db/real_events.py):
for each station near the stadium, count the trips that start there on the event day and do not end at Bukit Jalil,
then subtract a normal day, taken as the median of the 28 days around it. The data is daily, so it says how many
people took the train that night, not at what time.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pandas as pd

RAPIDRAIL_URL = "https://storage.data.gov.my/transportation/rail/rapidrail_{year}_daily.parquet"
DATASET_PAGE = "https://data.gov.my/data-catalogue/ridership_od_rapidrail_daily"
VENUE_STATION = "SP17: Bukit Jalil"
NEARBY_STATIONS = [
    "SP17: Bukit Jalil", "SP18: Sri Petaling", "SP16: Sungai Besi", "SP19: Awan Besar",
    "SP20: Muhibbah", "SP21: Alam Sutera", "SP15: Bandar Tasik Selatan",
]
GROUP_LABELS = {
    "kj_monorail_kajang": "Kelana Jaya, Monorail or MRT Kajang",
    "ampang_putrajaya": "Ampang Line or MRT Putrajaya",
    "direct": "Direct on Sri Petaling Line",
}


# ---------- loading

def load_ridership(year: int, cache_dir: Path) -> pd.DataFrame:
    """Rapid Rail daily origin-destination ridership for one year, downloaded once and cached as parquet."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    path = cache_dir / f"rapidrail_{year}_daily.parquet"
    if not path.exists():
        import requests

        url = RAPIDRAIL_URL.format(year=year)
        print(f"downloading {url}")
        with requests.get(url, stream=True, timeout=300) as r:
            r.raise_for_status()
            tmp = path.with_suffix(".part")
            with open(tmp, "wb") as f:
                for chunk in r.iter_content(1 << 20):
                    f.write(chunk)
            tmp.rename(path)
    d = pd.read_parquet(path)
    d["date"] = pd.to_datetime(d["date"])
    return d


# ---------- measuring a night

def _daily_extra(per_day: pd.DataFrame, day: pd.Timestamp) -> tuple[pd.Series, pd.Series, pd.Series]:
    normal = per_day.rolling(28, center=True, min_periods=7).median()
    on_night = per_day.loc[day]
    usual = normal.loc[day]
    return on_night, usual, (on_night - usual).clip(lower=0).round()


def measure_night(d: pd.DataFrame, date: str) -> dict[str, Any]:
    """Extra trips leaving each station near the stadium on the night, against a normal day."""
    day = pd.Timestamp(date)
    exits = d[d.origin.isin(NEARBY_STATIONS) & ~d.destination.str.startswith("A0") & (d.destination != VENUE_STATION)]
    per_day = exits.groupby(["date", "origin"]).ridership.sum().unstack().fillna(0)
    on_night, usual, extra = _daily_extra(per_day, day)
    rows = [{
        "station": s.split(": ")[1], "code": s.split(": ")[0],
        "trips_on_night": int(on_night.get(s, 0)), "trips_normal_day": int(usual.get(s, 0)), "extra_trips": int(extra.get(s, 0)),
    } for s in NEARBY_STATIONS]
    rows.sort(key=lambda r: -r["extra_trips"])
    return {"date": date, "weekday": day.day_name(), "rail_exits": sum(r["extra_trips"] for r in rows), "stations": rows}


def line_group(destination: str) -> str:
    """Which transfer group a destination station falls in, for riders leaving Bukit Jalil.

    SP stations, and the shared trunk AG1–AG11 (Sentul Timur to Chan Sow Lin), are direct on the Sri Petaling Line.
    The Ampang branch (AG12 onwards) and MRT Putrajaya (PY) are the midnight group; Kelana Jaya (KJ), Monorail (MR)
    and MRT Kajang (KG) are the 23:30 group. An interchange station is grouped by the code the dataset gives it."""
    m = re.match(r"\s*([A-Z]+)(\d+)", destination)
    if not m:
        return "other"
    pre, num = m.group(1), int(m.group(2))
    if pre == "SP" or (pre == "AG" and num <= 11):
        return "direct"
    if pre in ("AG", "PY"):
        return "ampang_putrajaya"
    if pre in ("KJ", "MR", "KG"):
        return "kj_monorail_kajang"
    return "other"


def transfer_shares(d: pd.DataFrame, date: str) -> dict[str, Any]:
    """Where the extra Bukit Jalil riders went that night, grouped by the line they had to reach."""
    day = pd.Timestamp(date)
    trips = d[(d.origin == VENUE_STATION) & ~d.destination.str.startswith("A0") & (d.destination != VENUE_STATION)].copy()
    trips["group"] = trips.destination.map(line_group)
    per_day = trips.groupby(["date", "group"]).ridership.sum().unstack().fillna(0)
    _, _, extra = _daily_extra(per_day, day)
    counts = {g: int(extra.get(g, 0)) for g in GROUP_LABELS}
    total = sum(counts.values())
    return {
        "extra_trips_by_group": counts,
        "extra_trips_other": int(extra.get("other", 0)),
        "shares": {g: round(v / total, 4) for g, v in counts.items()} if total else None,
    }


# ---------- building the Control Centre scenario

def _v(base: dict[str, Any], key: str) -> Any:
    return base[key]["value"]


def build_scenario(night: dict[str, Any], event: dict[str, Any], base: dict[str, Any]) -> dict[str, Any]:
    """The scenario JSON the Control Centre loads, in the same shape as its built-in sample."""
    st = {s["code"]: s for s in night["stations"]}
    bj, sp = st["SP17"]["extra_trips"], st["SP18"]["extra_trips"]
    rail = bj + sp
    no_show = _v(base, "noShow")
    attending = event["tickets"] * (1 - no_show)
    lrt = rail / attending
    other = _v(base, "nonRailModeShare")
    other_total = sum(other.values())
    mode_share = {"LRT": round(lrt, 4), **{k: round((1 - lrt) * v / other_total, 4) for k, v in other.items()}}

    times = dict(event["times"])
    if not times.get("gatesOpen"):
        times["gatesOpen"] = "17:00"
    tr = base["lrtTransfer"]
    measured = (night.get("transfer") or {}).get("shares")
    shares = measured or tr["value"]
    deadlines = {**tr["deadlines"], "direct": times["lastTrain"]}
    lrt_transfer = {f"{GROUP_LABELS[g]} (board by {deadlines[g]})": shares[g] for g in ("kj_monorail_kajang", "ampang_putrajaya", "direct")}

    return {
        "_generated": {
            "by": "backend/build_scenario.py",
            "event": f"{event['title']}, {night['date']}",
            "from_data_gov_my": ["modeShare.LRT", "lrtSplit.without", "commuters.bj", "commuters.sp"] + (["lrtTransfer"] if measured else []),
            "published": ["tickets", "times", "carParks"],
            "dataset": DATASET_PAGE,
        },
        "tickets": event["tickets"], "noShow": no_show, "answered": _v(base, "answered"), "flexible": _v(base, "flexible"),
        "times": times,
        "modeShare": mode_share,
        "lrtTransfer": lrt_transfer,
        "gateRate": _v(base, "gateRate"),
        "nodes": _v(base, "nodes"),
        "carExit": _v(base, "carExit"), "roadCap": _v(base, "roadCap"), "shuttleShift": _v(base, "shuttleShift"),
        "background": _v(base, "background"),
        "lrtSplit": {"without": {"bj": round(bj / rail, 4), "sp": round(sp / rail, 4)}, "with": _v(base, "lrtSplitWith")},
        "commuters": {"bj": st["SP17"]["trips_normal_day"], "sp": st["SP18"]["trips_normal_day"], "eveningShare": _v(base, "commuterEveningShare")},
        "carParks": _v(base, "carParks"),
        "waves": _v(base, "waves"), "waveShare": _v(base, "waveShare"),
        "destinations": _v(base, "destinations"),
        "line": _v(base, "line"),
    }
