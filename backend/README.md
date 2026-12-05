# OrbitKL backend

Python scripts that turn data.gov.my ridership into the scenario the Control Centre replays.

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
