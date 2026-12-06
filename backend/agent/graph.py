"""The planner as a LangGraph graph.

read_event ─► confirm ─► plan_scenario ─► propose_cases ─► simulate_cases ─► write_briefing
  (Gemini       (pauses for the         (past nights      (Gemini, within    (sim/okl-sim.js,   (Gemini, from the
   vision)       operator to check       at Bukit Jalil)   the knobs' limits)  via Node)          numbers only)
                 the form)

The confirm step uses LangGraph's interrupt(): the graph stops, the page shows the form, and the operator's
confirmed form resumes it (Command(resume=form)). A typed form that is already confirmed skips the pause.
"""
from __future__ import annotations

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from .cases import normalize_form
from .pipeline import PlanState, plan_scenario, propose_cases, read_event, simulate_cases, write_briefing


def confirm(state: PlanState) -> PlanState:
    if state.get("confirmed"):
        return {}
    answer = interrupt({"form": state["form"], "unsure": state.get("unsure", []), "notes": state.get("notes", [])})
    return {"form": normalize_form(answer or state["form"]), "confirmed": True}


def build_graph():
    g = StateGraph(PlanState)
    for name, fn in (("read_event", read_event), ("confirm", confirm), ("plan_scenario", plan_scenario),
                     ("propose_cases", propose_cases), ("simulate_cases", simulate_cases), ("write_briefing", write_briefing)):
        g.add_node(name, fn)
    g.add_edge(START, "read_event")
    g.add_edge("read_event", "confirm")
    g.add_edge("confirm", "plan_scenario")
    g.add_edge("plan_scenario", "propose_cases")
    g.add_edge("propose_cases", "simulate_cases")
    g.add_edge("simulate_cases", "write_briefing")
    g.add_edge("write_briefing", END)
    return g.compile(checkpointer=MemorySaver())
