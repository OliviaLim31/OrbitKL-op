"""OrbitKL local server: the Control Centre page plus the AI planner API (LangGraph + Gemini).

    cd backend
    pip install -r requirements.txt
    cp .env.example .env        # then put your Gemini key in .env (never commit it)
    python server.py            # open http://localhost:8000

Only the page's own files are served (index.html, sim/, data/, the map data); backend/ and .env are not.
"""
from __future__ import annotations

import base64
import json
import os
import sys
import uuid
from pathlib import Path
from typing import Any, Optional

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))

from plan_cli import load_env  # noqa: E402

load_env()

import uvicorn  # noqa: E402
from fastapi import FastAPI, File, Form, HTTPException, UploadFile  # noqa: E402
from fastapi.responses import FileResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
from langgraph.types import Command  # noqa: E402
from pydantic import BaseModel  # noqa: E402

from agent import llm  # noqa: E402
from agent.graph import build_graph  # noqa: E402
from agent.pipeline import summary  # noqa: E402

app = FastAPI(title="OrbitKL AI planner")
graph = build_graph()
MAX_IMAGE = 8 * 1024 * 1024


def _paused(result: dict[str, Any], config: dict[str, Any]) -> Optional[dict[str, Any]]:
    """The interrupt payload if the graph stopped at the confirm step."""
    if result.get("__interrupt__"):
        return result["__interrupt__"][0].value
    snap = graph.get_state(config)
    for task in snap.tasks or []:
        if task.interrupts:
            return task.interrupts[0].value
    return None


def _finish(tid: str, result: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    paused = _paused(result, config)
    if paused is not None:
        return {"thread_id": tid, "status": "confirm", **paused}
    out = summary(result)
    (ROOT / "data" / "ai_latest.json").write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    runs = ROOT / "data" / "ai_runs"
    runs.mkdir(exist_ok=True)
    (runs / f"{out['created'].replace(':', '').replace('+', 'Z')}.json").write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    return {"thread_id": tid, "status": "done", **out}


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {"ok": True, "gemini": llm.available(), "model": llm.MODEL if llm.available() else None}


@app.post("/api/plan/start")
async def start(image: Optional[UploadFile] = File(None), form: Optional[str] = Form(None), confirmed: bool = Form(False)) -> dict[str, Any]:
    """Begin a plan from a photo (stops for the operator to confirm the form) or from a typed, confirmed form."""
    state: dict[str, Any] = {"form": json.loads(form) if form else {}, "confirmed": confirmed and not image}
    if image is not None:
        data = await image.read()
        if len(data) > MAX_IMAGE:
            raise HTTPException(413, "The image is larger than 8 MB.")
        state.update(image_b64=base64.b64encode(data).decode(), image_mime=image.content_type or "image/jpeg")
    tid = uuid.uuid4().hex
    config = {"configurable": {"thread_id": tid}}
    try:
        return _finish(tid, graph.invoke(state, config), config)
    except RuntimeError as e:
        raise HTTPException(500, str(e)) from e


class Confirm(BaseModel):
    form: dict[str, Any]


@app.post("/api/plan/{tid}/confirm")
def confirm(tid: str, body: Confirm) -> dict[str, Any]:
    """Resume a paused plan with the form the operator checked."""
    config = {"configurable": {"thread_id": tid}}
    if not graph.get_state(config).next:
        raise HTTPException(404, "No plan is waiting for confirmation with this id.")
    try:
        return _finish(tid, graph.invoke(Command(resume=body.form), config), config)
    except RuntimeError as e:
        raise HTTPException(500, str(e)) from e


# the page and its own files only
app.mount("/sim", StaticFiles(directory=ROOT / "sim"), name="sim")
app.mount("/data", StaticFiles(directory=ROOT / "data"), name="data")


@app.get("/")
def page() -> FileResponse:
    return FileResponse(ROOT / "index.html")


@app.get("/bukit_jalil_osm.json")
def osm() -> FileResponse:
    return FileResponse(ROOT / "bukit_jalil_osm.json")


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8000"))
    print(f"OrbitKL: http://localhost:{port}  (Gemini {'on, ' + llm.MODEL if llm.available() else 'off: set GEMINI_API_KEY in backend/.env'})")
    uvicorn.run(app, host="127.0.0.1", port=port)
