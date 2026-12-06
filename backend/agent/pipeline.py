"""The planner's steps. graph.py wires them into a LangGraph graph; plan_cli.py runs them in a row."""
from __future__ import annotations

import base64
from datetime import datetime, timezone
from typing import Any, TypedDict

from . import llm
from .cases import apply_changes, base_from_form, clamp_changes, fallback_cases, normalize_form, run_simulations, template_briefing


class PlanState(TypedDict, total=False):
    image_b64: str
    image_mime: str
    form: dict[str, Any]
    unsure: list[str]
    confirmed: bool
    planned: dict[str, Any]
    cases: list[dict[str, Any]]
    results: list[dict[str, Any]]
    briefing: str
    gemini_steps: list[str]
    notes: list[str]


def _note(state: PlanState, text: str) -> list[str]:
    return [*state.get("notes", []), text]


def read_event(state: PlanState) -> PlanState:
    """A photo becomes a filled-in form (Gemini vision); a typed form is just cleaned."""
    if state.get("image_b64"):
        if not llm.available():
            return {"form": normalize_form(state.get("form") or {}), "unsure": [],
                    "notes": _note(state, "No Gemini key is set, so the photo was not read: please fill the form.")}
        try:
            got = llm.extract_event(base64.b64decode(state["image_b64"]), state.get("image_mime") or "image/jpeg")
            unsure = [u for u in got.pop("unsure", []) if isinstance(u, str)]
            return {"form": normalize_form(got), "unsure": unsure,
                    "gemini_steps": [*state.get("gemini_steps", []), "read the photo"]}
        except Exception as e:  # noqa: BLE001 - any model failure falls back to the form
            return {"form": normalize_form(state.get("form") or {}), "unsure": [],
                    "notes": _note(state, f"Gemini could not read the photo ({type(e).__name__}); please fill the form.")}
    return {"form": normalize_form(state.get("form") or {}), "unsure": state.get("unsure", [])}


def plan_scenario(state: PlanState) -> PlanState:
    return {"planned": base_from_form(state["form"])}


def propose_cases(state: PlanState) -> PlanState:
    """What-if cases: Gemini's, checked against the knobs' limits, or the fixed set."""
    cases, update = [], {}
    if llm.available():
        try:
            seen = set()
            for c in llm.propose_cases(state["form"], state["planned"]):
                ch = clamp_changes(c.get("changes"))
                title = str(c.get("title") or "").strip()[:80]
                if ch and title and title.lower() not in seen:
                    seen.add(title.lower())
                    cases.append({"title": title, "why": str(c.get("why") or "")[:240], "changes": ch})
            update["gemini_steps"] = [*state.get("gemini_steps", []), "proposed the cases"]
        except Exception as e:  # noqa: BLE001
            update["notes"] = _note(state, f"Gemini could not propose cases ({type(e).__name__}); using the fixed set.")
    if len(cases) < 3:
        cases = [{**c, "changes": clamp_changes(c["changes"])} for c in fallback_cases(state["form"])]
    planned = {"title": "As planned", "why": "The event as confirmed, with the OrbitKL release-wave plan.", "changes": {}}
    return {**update, "cases": [planned, *cases[:8]]}


def simulate_cases(state: PlanState) -> PlanState:
    """Run every case through the shared simulation; these numbers are the only ones reported."""
    scenarios = [apply_changes(state["planned"], c["changes"]) for c in state["cases"]]
    metrics = run_simulations(scenarios)
    results = [{**c, "id": i, "scenario": sc, "metrics": m} for i, (c, sc, m) in enumerate(zip(state["cases"], scenarios, metrics))]
    return {"results": results}


def write_briefing(state: PlanState) -> PlanState:
    if llm.available():
        try:
            return {"briefing": llm.write_briefing(state["form"], state["results"]),
                    "gemini_steps": [*state.get("gemini_steps", []), "wrote the briefing"]}
        except Exception as e:  # noqa: BLE001
            return {"briefing": template_briefing(state["form"], state["results"]),
                    "notes": _note(state, f"Gemini could not write the briefing ({type(e).__name__}); this one is from a template.")}
    return {"briefing": template_briefing(state["form"], state["results"])}


def summary(state: PlanState) -> dict[str, Any]:
    """What the page receives and data/ai_latest.json keeps."""
    return {
        "created": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "form": state.get("form"), "unsure": state.get("unsure", []),
        "briefing": state.get("briefing", ""), "results": state.get("results", []),
        "gemini_steps": state.get("gemini_steps", []), "model": llm.MODEL if state.get("gemini_steps") else None,
        "notes": state.get("notes", []),
    }


def run_plan(form: dict[str, Any]) -> dict[str, Any]:
    """All steps in a row for a confirmed form (no LangGraph needed)."""
    state: PlanState = {"form": form, "confirmed": True}
    for step in (read_event, plan_scenario, propose_cases, simulate_cases, write_briefing):
        state = {**state, **step(state)}
    return summary(state)
