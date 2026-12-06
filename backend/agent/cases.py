"""The parts of the planner that need no AI: event form -> scenario, what-if changes -> scenarios, and running them.

Every number the planner reports comes from the shared simulation (sim/okl-sim.js, run with Node), never from the model.
"""
from __future__ import annotations

import copy
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

BACKEND = Path(__file__).resolve().parents[1]
ROOT = BACKEND.parent
sys.path.insert(0, str(BACKEND))
from orbitkl_data import build_scenario  # noqa: E402

HHMM = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")
KNOBS: dict[str, tuple[float, float]] = {
    "turnout": (0.5, 1.0), "lrtShare": (0.2, 0.7), "carShare": (0.05, 0.4),
    "showEndDelayMin": (-30, 90), "gatesOpenShiftMin": (-60, 60),
    "trainCapFactor": (0.3, 1.3), "bjAccessFactor": (0.3, 1.5), "spAccessFactor": (0.3, 1.5),
    "shuttleFactor": (0.0, 2.0), "ehailFactor": (0.2, 2.0), "carExitFactor": (0.3, 1.5),
    "walkFactor": (1.0, 2.0), "gateRateFactor": (0.5, 1.5),
}


# ---------- time on the replay clock: minutes after 15:00, so 00:30 is 570

def to_t(s: str) -> int:
    h, m = map(int, s.split(":"))
    if h < 12:
        h += 24
    return h * 60 + m - 15 * 60


def from_t(t: int) -> str:
    m = 15 * 60 + int(round(t))
    return f"{(m // 60) % 24:02d}:{m % 60:02d}"


def clean_time(v: Any, fallback: str) -> str:
    s = str(v or "").strip().replace(".", ":")
    mt = HHMM.match(s)
    return f"{int(mt.group(1)):02d}:{mt.group(2)}" if mt else fallback


def normalize_form(d: dict[str, Any]) -> dict[str, Any]:
    """Form values made safe for the simulation: valid HH:MM, times in order, within 15:00 to 02:00."""
    f = {
        "title": str(d.get("title") or "New event")[:120],
        "date": d.get("date") or None,
        "venue": str(d.get("venue") or "TM Stadium Nasional, Bukit Jalil")[:120],
        "tickets": int(min(200000, max(1000, float(d.get("tickets") or 60000)))),
        "gatesOpen": clean_time(d.get("gatesOpen"), "17:00"),
        "showStart": clean_time(d.get("showStart"), "20:30"),
        "showEnd": clean_time(d.get("showEnd"), "23:00"),
        "lastTrain": clean_time(d.get("lastTrain"), "00:00"),
        "weather": d.get("weather") if d.get("weather") in ("dry", "rain", "unknown") else "unknown",
        "notes": str(d.get("notes") or "")[:600],
    }
    t = {k: min(660, max(0, to_t(f[k]))) for k in ("gatesOpen", "showStart", "showEnd", "lastTrain")}
    t["showStart"] = max(t["showStart"], t["gatesOpen"] + 30)
    t["showEnd"] = max(t["showEnd"], t["showStart"] + 60)
    t["lastTrain"] = min(660, max(t["lastTrain"], t["showEnd"]))
    t["showEnd"] = min(t["showEnd"], t["lastTrain"])
    for k, v in t.items():
        f[k] = from_t(v)
    return f


# ---------- the planned scenario for a new event

def calibration(nights: list[dict[str, Any]], no_show: float) -> dict[str, float]:
    """LRT share and Bukit Jalil / Sri Petaling split averaged over the measured nights."""
    shares, bj_all, rail_all = [], 0, 0
    for n in nights:
        st = {s["code"]: s["extra_trips"] for s in n["stations"]}
        rail = st.get("SP17", 0) + st.get("SP18", 0)
        shares.append(rail / (n["attendance"] * (1 - no_show)))
        bj_all += st.get("SP17", 0)
        rail_all += rail
    return {"lrtShare": sum(shares) / len(shares), "bjSplit": bj_all / rail_all}


def base_from_form(form: dict[str, Any]) -> dict[str, Any]:
    """Planned scenario for the event: published facts from the form, LRT behaviour from past nights at Bukit Jalil."""
    base = json.loads((BACKEND / "scenario_base.json").read_text(encoding="utf-8"))
    nights = json.loads((ROOT / "data" / "real_nights_bukit_jalil.json").read_text(encoding="utf-8"))["nights"]
    cal = calibration(nights, base["noShow"]["value"])
    ref = next((n for n in nights if n["date"] == "2023-11-22"), nights[0])
    normal = {s["code"]: s["trips_normal_day"] for s in ref["stations"]}
    att = form["tickets"] * (1 - base["noShow"]["value"])
    rail = att * cal["lrtShare"]
    night = {"date": form.get("date") or "", "stations": [
        {"code": "SP17", "extra_trips": round(rail * cal["bjSplit"]), "trips_normal_day": normal.get("SP17", 2650)},
        {"code": "SP18", "extra_trips": round(rail * (1 - cal["bjSplit"])), "trips_normal_day": normal.get("SP18", 1204)},
    ]}
    event = {"title": form["title"], "tickets": form["tickets"],
             "times": {k: form[k] for k in ("gatesOpen", "showStart", "showEnd", "lastTrain")}}
    sc = build_scenario(night, event, base)
    sc["_generated"] = {
        "by": "backend/agent (planned scenario)",
        "event": f"{form['title']}{', ' + form['date'] if form.get('date') else ''}",
        "from_past_nights": f"LRT share {cal['lrtShare']:.3f} and Bukit Jalil split {cal['bjSplit']:.3f}, averaged over {len(nights)} measured nights",
        "from_form": ["tickets", "times"],
    }
    if form["weather"] == "rain":  # rain slows walking and pushes some drivers to the train
        sc = apply_changes(sc, {"walkFactor": 1.25})
    return sc


# ---------- what-if changes

def clamp_changes(ch: dict[str, Any] | None) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in (ch or {}).items():
        if v is None:
            continue
        if k == "lastTrain":
            t = clean_time(v, "")
            if t and 480 <= to_t(t) <= 660:  # 23:00 to 02:00
                out[k] = t
        elif k in KNOBS:
            lo, hi = KNOBS[k]
            try:
                out[k] = round(min(hi, max(lo, float(v))), 3)
            except (TypeError, ValueError):
                pass
    return out


def _set_shares(ms: dict[str, float], fixed: dict[str, float]) -> dict[str, float]:
    """Set some mode shares and rescale the others so all add up to 1."""
    rest_keys = [k for k in ms if k not in fixed]
    rest_now = sum(ms[k] for k in rest_keys) or 1
    left = max(0.0, 1 - sum(fixed.values()))
    out = {k: round(ms[k] * left / rest_now, 4) for k in rest_keys}
    out.update({k: round(v, 4) for k, v in fixed.items()})
    return {k: out[k] for k in ms}


def apply_changes(base: dict[str, Any], changes: dict[str, Any]) -> dict[str, Any]:
    ch = clamp_changes(changes)
    sc = copy.deepcopy(base)
    if "turnout" in ch:
        sc["noShow"] = round(1 - ch["turnout"], 3)
    fixed = {}
    if "lrtShare" in ch:
        fixed["LRT"] = ch["lrtShare"]
    if "carShare" in ch:
        fixed["Car"] = ch["carShare"]
    if fixed:
        if sum(fixed.values()) > 0.95:
            fixed = {k: v * 0.95 / sum(fixed.values()) for k, v in fixed.items()}
        sc["modeShare"] = _set_shares(sc["modeShare"], fixed)
    tm = {k: to_t(v) for k, v in sc["times"].items()}
    if "gatesOpenShiftMin" in ch:
        tm["gatesOpen"] = min(tm["showStart"] - 30, max(0, tm["gatesOpen"] + ch["gatesOpenShiftMin"]))
    if "lastTrain" in ch:
        tm["lastTrain"] = to_t(ch["lastTrain"])
    if "showEndDelayMin" in ch:
        tm["showEnd"] = tm["showEnd"] + ch["showEndDelayMin"]
    tm["showEnd"] = min(max(tm["showEnd"], tm["showStart"] + 60), tm["lastTrain"], 660)
    tm["lastTrain"] = max(tm["lastTrain"], tm["showEnd"])
    sc["times"] = {k: from_t(v) for k, v in tm.items()}
    n = sc["nodes"]
    if "trainCapFactor" in ch:
        sc.setdefault("line", {"trainCap": 1200, "cityShareDirect": 0.5})
        sc["line"]["trainCap"] = round(sc["line"].get("trainCap", 1200) * ch["trainCapFactor"])
    if "bjAccessFactor" in ch:
        n["bj"]["svc"] = round(n["bj"]["svc"] * ch["bjAccessFactor"])
    if "spAccessFactor" in ch:
        n["sp"]["svc"] = round(n["sp"]["svc"] * ch["spAccessFactor"])
    for key, node in (("shuttleFactor", "hub"), ("ehailFactor", "eh")):
        if key in ch:  # keep a trickle so queues still drain
            n[node]["svc"] = {m: max(5, round(v * ch[key])) for m, v in n[node]["svc"].items()}
    if "carExitFactor" in ch:
        sc["carExit"] = {m: max(5, round(v * ch["carExitFactor"])) for m, v in sc["carExit"].items()}
    if "walkFactor" in ch:
        for node in n.values():
            node["walk"] = min(40, max(1, round(node["walk"] * ch["walkFactor"])))
    if "gateRateFactor" in ch:
        sc["gateRate"] = max(20, round(sc["gateRate"] * ch["gateRateFactor"]))
    return sc


def fallback_cases(form: dict[str, Any]) -> list[dict[str, Any]]:
    """Fixed what-if cases, used when Gemini is not available or its answer is unusable."""
    cases = [
        {"title": "Heavy rain at the exit", "why": "Rain slows walking, cuts e-hailing supply and pushes drivers onto the train.",
         "changes": {"walkFactor": 1.5, "ehailFactor": 0.6, "lrtShare": 0.5}},
        {"title": "Encore runs 30 minutes late", "why": "A late finish squeezes the time left before the transfer cut-offs and the last train.",
         "changes": {"showEndDelayMin": 30}},
        {"title": "Train fault: half the space on each train", "why": "A shorter or crowded train halves how many people each departure takes.",
         "changes": {"trainCapFactor": 0.5}},
        {"title": "Full house: every ticket holder comes", "why": "No no-shows is the worst case for every queue.",
         "changes": {"turnout": 1.0}},
        {"title": "More fans drive", "why": "If parking is believed to be available, more fans drive and the roads and car parks fill.",
         "changes": {"carShare": 0.3}},
        {"title": "Faregates at Bukit Jalil slow down", "why": "A ticketing fault or crowd control at the faregates cuts how fast people reach the platform.",
         "changes": {"bjAccessFactor": 0.6}},
    ]
    if to_t(form["lastTrain"]) > to_t("00:00"):
        cases.append({"title": "No extended LRT service", "why": "If the later service is not confirmed, the last train leaves at midnight.",
                      "changes": {"lastTrain": "00:00"}})
    return cases


# ---------- running

def run_simulations(scenarios: list[dict[str, Any]]) -> list[dict[str, Any]]:
    node = shutil.which("node")
    if not node:
        raise RuntimeError("Node.js is needed to run the simulation (https://nodejs.org); `node` was not found.")
    p = subprocess.run([node, str(BACKEND / "agent" / "sim_runner.js")], input=json.dumps(scenarios),
                       capture_output=True, text=True, timeout=180, cwd=str(ROOT))
    if p.returncode != 0:
        raise RuntimeError("simulation failed: " + p.stderr[-800:])
    return json.loads(p.stdout)


def cleared_text(m: dict[str, Any]) -> str:
    return "not cleared by 02:00" if m["clearedMin"] >= 660 else f"cleared by {m['cleared']}"


def is_risky(r: dict[str, Any], base: dict[str, Any]) -> bool:
    """A case breaks the plan if many more fans miss a connection, Bukit Jalil overflows, or clearing slips 20+ minutes."""
    w, b = r["metrics"]["with"], base["metrics"]["with"]
    return w["missed"] > max(100, 2 * b["missed"]) or w["bjPeakPct"] > 100 or w["clearedMin"] > b["clearedMin"] + 20


def template_briefing(form: dict[str, Any], results: list[dict[str, Any]]) -> str:
    """Plain briefing from the numbers, used when Gemini is not available."""
    base = results[0]["metrics"]
    lines = [f"{form['title']}: as planned, the release-wave plan leaves {base['with']['missed']:,} fans missing a connection "
             f"(against {base['without']['missed']:,} without it); the precinct is {cleared_text(base['with'])} "
             f"instead of {cleared_text(base['without']).replace('cleared by ', '')}."]
    risky = [r for r in results[1:] if is_risky(r, results[0])]
    worst = max(results[1:], key=lambda r: (r["metrics"]["with"]["missed"], r["metrics"]["with"]["clearedMin"]), default=None)
    if worst:
        w = worst["metrics"]["with"]
        lines.append(f"The hardest case is '{worst['title']}': even with the plan, {w['missed']:,} fans miss a connection, "
                     f"Bukit Jalil peaks at {w['bjPeakPct']}% of its holding space and the precinct is {cleared_text(w)}.")
    if risky:
        lines.append("Prepare for: " + "; ".join(f"{r['title']} ({r['metrics']['with']['missed']:,} missed, Bukit Jalil {r['metrics']['with']['bjPeakPct']}%)" for r in risky) + ".")
    else:
        lines.append("In every case tested, the plan holds: few missed connections, Bukit Jalil within its holding space, no late clearing.")
    lines.append("These are simulated outcomes from estimated inputs; the LRT share comes from past nights at Bukit Jalil (data.gov.my).")
    return " ".join(lines)
