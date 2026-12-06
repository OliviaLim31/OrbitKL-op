# OrbitKL backend

Two parts:
- **Data:** Python scripts that turn data.gov.my ridership into the scenario the Control Centre replays.
- **AI planner:** a LangGraph agent with Gemini that turns a new event into simulated what-if cases.

```
data.gov.my Rapid Rail daily OD (parquet)
        │  fetch_real_nights.py
        ▼
data/real_nights_bukit_jalil.json   extra rail trips per station on each event night,
        │                           plus where Bukit Jalil riders went (transfer groups)
        │  build_scenario.py  + events.json (published facts) + scenario_base.json (estimates)
        ▼
data/scenario.json                  loaded by index.html when the page opens
```

## Run

```bash
cd backend
pip install -r requirements.txt
python fetch_real_nights.py      # needs internet the first time; caches the parquet in backend/cache/
python build_scenario.py         # Coldplay, 22 Nov 2023 (pass another date for another night)
```

Then serve the repository root (`python3 -m http.server 8000`) and open the page. The scenario JSON box at the bottom of the page shows what was loaded, including a `_generated` note listing which numbers came from data.gov.my.

## Files

| File | What it holds |
|---|---|
| `orbitkl_data.py` | Loading, measuring a night, transfer groups, building the scenario |
| `fetch_real_nights.py` | Downloads the ridership and writes `data/real_nights_bukit_jalil.json` |
| `build_scenario.py` | Writes `data/scenario.json` for one night |
| `events.json` | Published facts per event: tickets, times, sources |
| `scenario_base.json` | Every other input, each marked `published`, `plan` or `estimate` |

## How a night is measured

For each station near the stadium, the script counts trips that:
- start at that station on the event day,
- do not end at Bukit Jalil (those are fans arriving),
- are not aggregate `A0` rows.

It then subtracts a normal day, taken as the median of the 28 days around the event. This follows the method in the OrbitKL backend by the teammate (`terryong31/orbit-kl`, `app/db/real_events.py`).

`transfer_shares` does the same for trips from Bukit Jalil, grouped by the line the rider had to reach:

| Group | Lines | Boarding deadline |
|---|---|---|
| Direct | Sri Petaling stations, and the shared AG1–AG11 trunk | Last train |
| Midnight group | Ampang branch (AG12 onwards), MRT Putrajaya | 00:00 |
| 23:30 group | Kelana Jaya, Monorail, MRT Kajang | 23:30 |

An interchange station is grouped by the code the dataset gives it. Until `fetch_real_nights.py` has run, the transfer shares stay as the estimate in `scenario_base.json`.

## What is still an estimate

The following are estimates, all listed in `scenario_base.json`:
- turnout
- how fans split between car, shuttle, e-hailing and walking
- station boarding rates and holding capacities
- gate rates
- road capacity
- release waves

The data is daily, so it fixes how many people took the train each night, not at what minute; the minute-by-minute crowd is simulated in `index.html`.

## AI planner (LangGraph + Gemini)

```
photo ─► read_event ─► confirm ─► plan_scenario ─► propose_cases ─► simulate_cases ─► write_briefing
form ──┘  (Gemini     (operator     (past nights      (Gemini, within    (sim/okl-sim.js    (Gemini, from the
          vision)      checks the    at Bukit Jalil)   the knobs' limits)  via Node)          numbers only)
                       form: LangGraph interrupt)
```

**Two ways in:**
- **Upload a poster, e-ticket or screenshot.** Gemini fills the form and marks the fields it had to guess. The graph pauses (`interrupt`) until the operator confirms the form in the page.
- **Type the form.** The planner skips the pause.

**What the AI does, and what it doesn't:**
- Gemini proposes what-if cases (rain, a late encore, a train fault, a full house, more drivers, faregate problems, no extended service, …). It can only use the simulation's knobs, and their limits are enforced in `agent/cases.py`.
- Every case runs through the same simulation as the page (`sim/okl-sim.js`, with Node).
- Gemini writes the briefing from those numbers. It never supplies a number itself.

**Without a key:** the planner uses a fixed set of cases and a template briefing.

### Run

You need Python 3.10+ and Node.js 18+.

```bash
cd backend
pip install -r requirements.txt
cp .env.example .env          # put GEMINI_API_KEY=... in .env; it is git-ignored
python server.py              # open http://localhost:8000 and click "Plan an event with AI"
```

- `server.py` serves the page and the API (`/api/health`, `/api/plan/start`, `/api/plan/{id}/confirm`). It serves only the page's own files, never `backend/` or `.env`.
- Each finished run is saved to `data/ai_latest.json`. The published page shows that run when no local agent is reachable, so commit it if you want the public page to show it.

**Command-line run without the page:** `python plan_cli.py [form.json]` uses the Coldplay example when no form is given.

| File | What it holds |
|---|---|
| `agent/graph.py` | The LangGraph graph (interrupt for confirmation, MemorySaver checkpointer) |
| `agent/pipeline.py` | The steps the graph runs |
| `agent/llm.py` | Gemini calls through `langchain-google-genai`, with structured output |
| `agent/cases.py` | Form → scenario, the knobs and their limits, fixed cases, running the simulation, template briefing |
| `agent/schemas.py` | Event form, what-if changes and Gemini's answers |
| `agent/sim_runner.js` | Runs `sim/okl-sim.js` for a batch of scenarios |
| `server.py`, `plan_cli.py` | The local server and the command line |

For a new event, the LRT share and the Bukit Jalil / Sri Petaling split are averaged from the measured nights in `data/real_nights_bukit_jalil.json`. Everything else comes from `scenario_base.json`.
