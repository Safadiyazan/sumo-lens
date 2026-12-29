# Proposal: SUMO Lens

**Status:** Shipped v1 (static web app + CLI + Colab + 5-city demo)
**Audience:** Traffic researchers, mobility engineers, city planners, policy makers, grant reviewers.

---

## TL;DR

**Eclipse SUMO** is the standard open-source traffic simulator, but its outputs are XML and tables that decision makers do not read. **SUMO Lens** turns any SUMO run into an interactive 3D playback on a real map, a paired A/B scorecard, and a shareable video clip—directly in the browser, with **no server, no account, and no file upload**.

If a researcher or engineer can move from a raw SUMO run to a clear, honest A/B visual in under 5 minutes, more evidence-based traffic proposals will reach decision makers intact.

---

## 1. The Problem

- **Communication gap:** Researchers spend days building plots or screen recordings from `fcd.xml`, only to lose spatial context and motion in static slides.
- **Setup friction:** Legacy 3D globe stacks (including our own earlier `Cesium-SUMO`, preserved at tag `v0-cesium-legacy`) required tokens, Node, Flask, and local setup per viewer.
- **Privacy blocker:** Agencies and consultants often cannot upload restricted corridor networks to third-party cloud platforms.
- **Real-data gap:** Synthetic toy grids rarely persuade city staff. Demonstrations need real streets (OpenStreetMap), real transit timetables (GTFS), and real speed checks (TomTom).

---

## 2. The Core Insight

You do not need a heavy server-side digital twin to communicate traffic behavior well. A **17 B/record binary format (`.sumoviz` v1)** plus a **static WebGL browser app** handles ~1-hour urban corridors (`~5K` agents) at 60 fps completely client-side—while keeping sensitive networks on the user's machine.

---

## 3. Falsifiable Hypothesis

> **If** we give researchers and engineers a zero-backend browser viewer that ingests SUMO + OSM + optional GTFS/TomTom via a compact binary bundle, **then** time from finished simulation to stakeholder-ready A/B clip drops from **days to < 5 minutes**, **because** setup, upload approval, and manual video compositing are eliminated.

---

## 4. Target Users & Use Cases

| User | Core Job | Demo / Workflow | Success Looks Like |
| :--- | :--- | :--- | :--- |
| **Researcher** | Present signal-control, transit priority, or demand results at conferences and grant briefings | Load A/B `.sumoviz`, inspect KPI delta, export 16:9 clip | Clip generated in `< 5 min` with seed count and calibration error visible |
| **Traffic Engineer** | Spot where a proposed plan helps or hurts compared to baseline | Scrub timeline, toggle `Speed` vs `Class`, inspect stop/lane tooltips | Clear root-cause identification on the same demand and random seed |
| **Policy Maker / Agency Staff** | Review a corridor proposal without installing software | Open one link, pick a city sample, watch baseline vs intervention | Understands trade-offs in `< 60 s` with zero jargon |
| **Educator / Student** | Show how signals, queues, and transit interact on real streets | Open live link, toggle 2D/3D and themes | Works immediately on a standard laptop |

---

## 5. Why the Five-City Demo Exists

The live demo proves the pipeline works across distinct urban street patterns and data availability:

| City | Centre | What It Demonstrates | Bundle Size (gz, Base / Intv) | Data Layers |
| :--- | :--- | :--- | :---: | :--- |
| **Zurich, Switzerland** | Bahnhofstrasse / HB | Dense tram + bus network, tight junctions | `4.0M` / `3.9M` | OSM + VBZ GTFS (CC0) + TomTom |
| **New York, US** | Midtown / Times Square | Signalized Manhattan grid, high arterial density | `4.3M` / `4.2M` | OSM + MTA GTFS + TomTom |
| **London, UK** | Oxford Circus / Trafalgar | Irregular historic network, bus priority corridors | `3.7M` / `3.6M` | OSM + TomTom |
| **Haifa, Israel** | Hadar / Bahá'í Gardens | Steep coastal terrain; graceful fallback with no probe coverage | `6.1M` / `5.9M` | OSM only (TomTom HTTP `400`) |
| **Rio de Janeiro, Brazil** | Centro | Broad avenues, major urban arterials | `3.8M` / `3.7M` | OSM + TomTom |

*Why corridor-scale samples instead of 10×10 km on the live site?* In our Zurich 10×10 km `--backbone` pilot (CI run `52273327435`, ~26 min), each arm reached **`88 MB` gzipped** (`176 MB` for A/B) and hit the browser's `8M` record cap. Five cities at that scale (`~880 MB`) would push GitHub Pages toward its `1 GB` limit and stall browser loads. The live site ships `~4 MB` bundles (`43 MB` total) for instant playback, while [`tools/sumo_osm_wizard.py`](../tools/sumo_osm_wizard.py) (`--allow-large --backbone`) supports larger offline/Colab runs.

---

## 6. Goals & Non-Goals

**Goals:**
1. Play a 1-hour corridor SUMO run in 3D on a real map in `< 10 s` on a standard laptop.
2. Compare two runs (Baseline vs Intervention) symmetrically on the same demand and seed.
3. Couple public transit schedules (`GTFS`) directly inside SUMO—not as fake visual overlays.
4. Keep restricted data 100% local (browser-only viewing + zero-dependency offline CLI).
5. Show honest limits on every scorecard (seed count, calibration coverage, RMSE/MAE, rejections).

**Non-Goals:**
- Not a traffic simulator inside the browser (SUMO runs via local CLI, Colab, or CI).
- Not a city-wide validated digital twin (samples are directional demonstrations).
- Not a replacement for SUMO's desktop GUI when debugging microscopic car-following code.

---

## 7. Alternatives Considered

| Option | Decision | Reason |
| :--- | :---: | :--- |
| SUMO desktop GUI | Rejected for sharing | Best for local debugging, poor for stakeholder links and video export |
| Heavy 3D globe stack (`Cesium-SUMO`) | Replaced | Required Cesium token, Node, Flask, and local install per viewer |
| Server-hosted cloud viewer | Rejected | Blocks NDA/DOT users who cannot upload restricted networks |
| Kinematic GTFS overlay | Rejected | Ghost pass-throughs; breaks A/B causality between cars and transit |
| **Static WebGL viewer + `.sumoviz` v1 + SUMO-native GTFS** | **Chosen** | Zero backend, private by default, real physics, instant sharing |

---

## 8. Success Metrics & Kill Criteria

| Metric | Target | Kill / Re-evaluate If |
| :--- | :--- | :--- |
| `.sumoviz` → exported 16:9 clip | `< 5 min` median | `> 15 min` median in moderated tests |
| Cold load to first frame (live sample) | `< 10 s` on laptop | `> 30 s` on standard broadband |
| Scorecards displaying provenance & limits | `100%` | Any result shown without seed/error context |
| Return usage (runs a 2nd scenario) | `> 30%` | `< 10%` after 90 days |

---

## 9. Key Risks & Mitigations

- **Synthetic demand looks falsely authoritative:** Every scorecard flags `singleSeedWarning` when `seedCount < 2` and displays calibration probe coverage and error.
- **Public data feeds move or fail:** Feed URL, service date, and capture timestamp are recorded in each bundle; missing feeds degrade gracefully (e.g., Haifa OSM-only).
- **Browser RAM limits at metro scale:** Hard caps (`8M` records, `25K` lanes, `256 MB` gzip) and `--backbone`/windowing flags documented in [FORMAT.md](FORMAT.md).
- **Visual overlap vs physics collisions:** Separate documented causes and mitigation tiers in [TRUST.md](TRUST.md) and [GTFS_TRANSIT_SYNC.md](GTFS_TRANSIT_SYNC.md).
