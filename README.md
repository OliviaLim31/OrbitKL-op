# OrbitKL Control Centre

A 3D digital twin of KL Sports City, Bukit Jalil, for event operations teams. It replays the night of **Coldplay, Music of the Spheres, Wednesday 22 November 2023** at TM Stadium Nasional. The replay runs from 15:00 to 02:00 and compares the night without OrbitKL against the night with OrbitKL's release-wave plan.

Live page: https://claude.ai/artifact/1sQeJ2agjSJ5irFshB2KVu

## What's on screen

- **3D map (first screen):** real OpenStreetMap buildings, roads, the LRT line, Gates A–E and car parks; day/night lighting that follows the simulated clock; and a congestion heatmap.
- **Timeline:** 15:00–02:00 with event marks (gates open, sunset, show, end, last train). Use play, drag, or hold Z / X. After you use the timeline, the arrow keys and WASD still move the map; press U to go back to the overview.
- **Places:** stations, hubs, gates, car parks, walk-outs, nearby bus stops, MRANTI Park and Park N' Ride. Each has a ring coloured by load. Click any label on the map, or use "More places…", to fly there.
- **Plan an event with AI (top bar):** upload a poster or fill a form, confirm it, and get simulated what-if cases with a briefing. It needs the local agent (`python backend/server.py`). The public page shows the last saved run instead.
- **Below the map:**
  - key figures
  - station and hub charts
  - each gate and each car park
  - the release plan
  - the "Real night check" against data.gov.my
  - Park N' Ride bays
  - schools nearby
  - the travel survey
  - a JSON box to load your own scenario

## Data: what is measured and what is estimated

| Item | Source | Status |
|---|---|---|
| Buildings, roads, gates, car park positions, bus stops | OpenStreetMap (ODbL) | Real |
| Extra rail trips that night per station (Bukit Jalil +31,367, Sri Petaling +2,518) | data.gov.my Rapid Rail daily origin–destination data, against the median of the four weeks around it | Real, daily totals only |
| Normal-day departures (Bukit Jalil 2,650, Sri Petaling 1,204) | data.gov.my | Real |
| 81,812 tickets | theSun | Real |
| Doors 17:00, show 21:00, LRT until 01:00 | Live Nation event guide, The Star | Real |
| Car park lots (A 150, B 907, C 1,020, D 147, E 700) | Perbadanan Stadium Malaysia | Real |
| Park N' Ride bays | Station pages, Malay Mail, Rapid KL | Real (published figures) |
| Turnout 95%, share of fans by car, shuttle, e-hailing and walking, 2.4 people per car | — | Estimated |
| Transfer shares and deadlines, station and gate capacities, train headways | — | Estimated |
| Minute-by-minute crowds and queues | Simulation in `index.html` | Simulated |

## Files

- `index.html`: the whole page (simulation, panels, 3D view with three.js from a CDN). On load it reads `data/scenario.json`; if that file is missing it uses its built-in copy of the same scenario.
- `bukit_jalil_osm.json`: OpenStreetMap extract of Bukit Jalil used for the 3D map.
- `data/real_nights_bukit_jalil.json`: measured rail figures for Coldplay (22 Nov 2023) and Blackpink (4 Mar 2023).
- `data/scenario.json`: the Coldplay scenario, built by the backend.
- `backend/`: Python scripts that fetch data.gov.my ridership, measure each event night and build `data/scenario.json`. See `backend/README.md`.
- `backend/agent/` and `backend/server.py`: the AI planner. It is a LangGraph agent with Gemini that reads an event photo or form, proposes what-if cases and runs each through the simulation. Start it with `python backend/server.py`; see `backend/README.md`.
- `sim/okl-sim.js`: the crowd simulation, shared by the page and the AI planner.
- `data/ai_latest.json`: the last AI planner run, shown on the public page.

## Run locally

The page fetches `bukit_jalil_osm.json`, so serve the folder rather than opening the file directly:

```bash
python3 -m http.server 8000
# then open http://localhost:8000
```
