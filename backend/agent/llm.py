"""Gemini calls for the planner (through LangChain, so they run as LangGraph node steps).

The key is read from the environment (GEMINI_API_KEY, e.g. from backend/.env) and never written anywhere.
Every function raises on failure; the graph catches it and falls back to fixed cases or a template.
"""
from __future__ import annotations

import base64
import json
import os
from typing import Any

from .cases import KNOBS
from .schemas import Briefing, CasePlan, ExtractedEvent

MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")


def available() -> bool:
    return bool(os.environ.get("GEMINI_API_KEY"))


def _chat():
    from langchain_google_genai import ChatGoogleGenerativeAI

    return ChatGoogleGenerativeAI(model=os.environ.get("GEMINI_MODEL", MODEL), google_api_key=os.environ["GEMINI_API_KEY"],
                                  temperature=0.2, timeout=60, max_retries=1)


def extract_event(image: bytes, mime: str) -> dict[str, Any]:
    """Read an event poster, ticket or screenshot into the form; guessed fields are listed in 'unsure'."""
    from langchain_core.messages import HumanMessage, SystemMessage

    system = ("You read event posters, e-tickets and screenshots for a crowd-operations team at TM Stadium Nasional, "
              "Bukit Jalil, Kuala Lumpur. Fill the event form from what the image shows. Times are 24-hour HH:MM in "
              "Malaysia time. If a field is not visible, put a sensible default and name the field in 'unsure': "
              "show end defaults to about 2.5 hours after the main act starts, last train to 00:00 unless extended "
              "service is mentioned, tickets to the venue's likely attendance. Never invent a date: leave it empty "
              "and mark it unsure if no date is shown.")
    msg = HumanMessage(content=[
        {"type": "text", "text": "Fill the event form from this image."},
        {"type": "image_url", "image_url": f"data:{mime};base64,{base64.b64encode(image).decode()}"},
    ])
    out = _chat().with_structured_output(ExtractedEvent).invoke([SystemMessage(content=system), msg])
    return out.model_dump()


def propose_cases(form: dict[str, Any], planned: dict[str, Any]) -> list[dict[str, Any]]:
    """Ask for what-if cases worth simulating for this event, using only the simulation's knobs."""
    from langchain_core.messages import HumanMessage, SystemMessage

    knobs = "\n".join(f"- {k}: {lo} to {hi}" for k, (lo, hi) in KNOBS.items()) + "\n- lastTrain: HH:MM between 23:00 and 02:00"
    system = ("You plan stress tests for the crowd leaving a concert at TM Stadium Nasional, Bukit Jalil. "
              "Propose five to eight distinct, realistic what-if cases for this event (weather, a late finish, "
              "rail faults, a full house, more drivers, faregate problems, transfer cut-offs and anything the event "
              "details suggest). Express each case only with these knobs; leave a knob out to keep the planned "
              "value:\n" + knobs + "\nDo not state outcomes or numbers: the simulation computes them.")
    user = json.dumps({"event": form, "planned": {
        "tickets": planned["tickets"], "times": planned["times"], "modeShare": planned["modeShare"],
        "lrtTransfer": planned["lrtTransfer"]}}, ensure_ascii=False)
    out = _chat().with_structured_output(CasePlan).invoke([SystemMessage(content=system), HumanMessage(content=user)])
    return [c.model_dump() for c in out.cases]


def write_briefing(form: dict[str, Any], results: list[dict[str, Any]]) -> str:
    """A short operator briefing written from the simulated numbers only."""
    from langchain_core.messages import HumanMessage, SystemMessage

    system = ("You brief the operations team for a concert exodus at Bukit Jalil. Write 4 to 7 plain sentences: "
              "how the release-wave plan does as planned, which cases still break (missed connections above zero, "
              "Bukit Jalil above 100% of holding space, late clearance) and what to prepare for each. Use only "
              "numbers that appear in the data; never invent figures. The first case is the plan as designed; "
              "'without' is no plan, 'with' is the OrbitKL plan.")
    table = [{"case": r["title"], "changes": r["changes"], "metrics": r["metrics"]} for r in results]
    out = _chat().with_structured_output(Briefing).invoke(
        [SystemMessage(content=system), HumanMessage(content=json.dumps({"event": form, "results": table}, ensure_ascii=False))])
    return out.briefing
