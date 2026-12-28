# SUMO Lens

**See your traffic simulation the way a mayor, a board, or a funder will: in 3D, on a real map, in one link.**

[![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/Safadiyazan/sumo-lens/blob/main/colab/sumo_runner.ipynb)
[![License: Apache-2.0](https://img.shields.io/badge/License-Apache_2.0-174EA6.svg)](LICENSE)

**Live app: https://safadiyazan.github.io/sumo-lens/**

## The problem

[Eclipse SUMO](https://eclipse.dev/sumo/) is the standard open traffic simulator. Its results are numbers and XML files. The people who decide (policy makers, city staff, funders) don't read XML. Researchers and engineers lose days turning a good result into a persuasive picture.

## What SUMO Lens does

Drop in a SUMO result. Get a 3D playback on a real map, a side-by-side A/B scorecard, and a slide-ready video clip. It runs in the browser. No server, no account, no upload. Your data stays on your machine.

- **Try it in 10 seconds.** Open the live app and pick a city: **Zurich, New York, London, Haifa, Rio de Janeiro**.
- **Compare two scenarios.** Baseline vs. change (for example fixed-time vs. actuated signals), with the same traffic and the same seed.
- **Use real data.** Real OpenStreetMap roads and buildings; optional real timetables (GTFS) for trams and buses; optional real speeds (TomTom) to calibrate the model.
- **Run your own.** Draw an area on the map, or use the Colab notebook or the CLI to run SUMO, then load the result.

## Why this approach

| Principle | What it means for you |
| :--- | :--- |
| **Light** | A static web page. Host it anywhere, or open it offline. |
| **Private** | Files never leave your browser. Sensitive networks stay local. |
| **Open** | Apache-2.0. Standard SUMO inputs and outputs. A small, documented file format (`.sumoviz`). |
| **Honest** | Every result shows its limits (seed count, calibration error, data source). |

## The five city samples

Each sample is a 10 × 10 km metro area centred on an iconic place: a 30-minute Wednesday morning-peak SUMO run, mid demand, on the main road network (arterials and tram) from OpenStreetMap, with a baseline and an intervention. Buses and trams follow the real public timetable (GTFS) and speeds are checked against TomTom where it has coverage. Samples are rebuilt by the [Build City Samples](.github/workflows/build-city-samples.yml) workflow.

| City | Centre | Timetable (GTFS) | TomTom check |
| :--- | :--- | :--- | :---: |
| Zurich, Switzerland | Bahnhofstrasse | VBZ | If covered |
| New York, US | Times Square | MTA Manhattan buses | If covered |
| London, UK | Trafalgar Square | TfL | If covered |
| Haifa, Israel | Bahai Gardens | Ministry of Transport | If covered |
| Rio de Janeiro, Brazil | Centro | Rio city transport secretariat | If covered |

Each bundle states which checks it passed. At 10 km scale minor streets are left out and the output is sampled every 5 s to fit the browser. See [Trust](docs/TRUST.md).

## Run your own

```bash
# 1. Any area, with A/B and real speeds
TOMTOM_API_FREE=<key> python3 tools/sumo_osm_wizard.py \
  --bbox=8.5345,47.3720,8.5455,47.3795 --ab-compare \
  --calibrate-tomtom --eval-baseline --gzip -o city.sumoviz

# 2. Add the real timetable for trams and buses
python3 tools/sumo_osm_wizard.py ... --gtfs zurich-vbz --gtfs-date 2027-01-13 --gtfs-start 07:30:00

# 3. Convert an existing SUMO run (offline, Python standard library only)
python3 tools/sumo_to_sumoviz.py --net net.xml --fcd fcd.xml -o run.sumoviz --gzip
```

No local SUMO? Use the [Colab notebook](colab/sumo_runner.ipynb). Restricted data? Use the CLI locally; never upload it to Colab.

## Who it is for

- **Researchers**: reproducible runs, paired A/B, calibration error reported.
- **Engineers**: fast visual debugging of signal plans, transit priority, closures.
- **Policy makers and funders**: a clear picture and a video clip they can show.

## Documentation

| Doc | Read it to learn |
| :--- | :--- |
| [PROPOSAL](docs/PROPOSAL.md) | Why this exists, who needs it, what success looks like |
| [PRD](docs/PRD.md) | Requirements and scope |
| [TDD](docs/TDD.md) | Architecture and performance limits; [file format and shortcuts](docs/FORMAT.md) |
| [Brand & UX](docs/BRAND_AND_UX.md) | Design principles and visual language |
| [User research](docs/UXR.md) | Personas, jobs to be done, test plan |
| [GTFS transit sync](docs/GTFS_TRANSIT_SYNC.md) | How real timetables are coupled to SUMO, with measured results |
| [Trust: validation, security, privacy](docs/TRUST.md) | What we measure, what we do not claim, how data is protected |

## The story

SUMO Lens is the successor to **Cesium-SUMO** (2023–24), a CesiumJS + Flask + MATLAB-bridge viewer for SUMO output. It worked, but it needed a Cesium token, Node, Flask, and a local setup per user. We kept the idea (see traffic in 3D) and removed the weight. The original stack remains at tag `v0-cesium-legacy` and branch `legacy/v0-cesium`.

## Develop

```bash
npm ci && npm run typecheck && npm test && npm run build
python3 -m py_compile tools/*.py
```

CI runs on every PR. Merges to `main` deploy to GitHub Pages. API keys are repository secrets and are never committed.

## License and credits

Apache-2.0. © Yazan Safadi — [safadiyazan@gmail.com](mailto:safadiyazan@gmail.com).
Map data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright) (ODbL) · Vector tiles by [OpenFreeMap](https://openfreemap.org/) · Simulation by [Eclipse SUMO](https://eclipse.dev/sumo/) (EPL-2.0) · Timetables: ZVV/VBZ (CC0), MTA · Speeds: TomTom · Optional basemap: Google Maps.
