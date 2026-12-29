# Trust: Validation, Security, Privacy & Licensing

**Principle:** Show exact numbers, state exact limits, and never claim more precision than the data supports.

---

## 1. Claims vs. Non-Claims

| What We Claim | What We Do NOT Claim |
| :--- | :--- |
| The viewer renders the exact trajectories SUMO produced (within documented quantization & caps) | That any sample is a fully calibrated digital twin of its city |
| Paired A/B scorecards compare Baseline vs Intervention on identical demand and random seed | Statistical significance from a single seed (`seedCount = 1`) |
| GTFS trams/buses run inside SUMO physics with real `<busStop>` and `--stop-output` evaluation | That zero SUMO collisions guarantees zero visual overlap on tight 3D turns |
| Held-out TomTom probe errors (RMSE/MAE) are reported honestly when coverage exists | City-wide accuracy when only a handful of lanes match probes |

Every `.sumoviz` bundle records its provenance in the manifest: `seedCount`, `warmupSec`, `calibration` split/coverage/errors, and `transit` feed/date/window/rejections.

---

## 2. Five-City Demo Provenance (Live on `main`)

| City | Bundle Size (gz, Base / Intv) | OSM + Demand | GTFS Timetable | TomTom Status |
| :--- | :---: | :--- | :--- | :--- |
| **Zurich, Switzerland** | `4.0M` / `3.9M` | Real OSM, 1h Wed AM peak | ZVV/VBZ 2027 (CC0) | Embedded probe check |
| **New York, US** | `4.3M` / `4.2M` | Real OSM, 1h Wed AM peak | MTA Manhattan buses | Embedded probe check |
| **London, UK** | `3.7M` / `3.6M` | Real OSM, 1h Wed AM peak | — | Embedded probe check |
| **Haifa, Israel** | `6.1M` / `5.9M` | Real OSM, 1h Wed AM peak | — | Unavailable (HTTP `400` no coverage); uncalibrated fallback |
| **Rio de Janeiro, Brazil** | `3.8M` / `3.7M` | Real OSM, 1h Wed AM peak | — | Embedded probe check |

*Grid sample:* `real-sumo-grid.sumoviz` (`84 KB`) is a synthetic 3×3 SUMO verification run with Blueprint 3D support.

---

## 3. Measured Benchmarks (Single Seed — Directional Only)

### Zurich Wednesday AM Peak (`2027-01-13`, `07:30–08:30`, `demand=medium`, `seed=42`)
Impact of low-hanging PT tuning (`jmIgnoreKeepClearTime="-1"`, `tram speedFactor="0.72"`, `bus speedFactor="0.85"`, `1.0 s` FCD sampling, commit `fc95ab3` → `9920596`):

| Metric | Before (`2.0 s` FCD) | After (`1.0 s` FCD) | Change |
| :--- | :---: | :---: | :---: |
| SUMO collision warnings (Base / Intv) | `0` / `0` | `0` / `0` | No collisions |
| GTFS trips matched | `188 / 338` | `188 / 338` | `143` tram, `45` bus |
| Baseline On-Time % (`OTP`) | `65.2%` | **`74.4%`** | **`+9.2 pp`** |
| Baseline Tram OTP / P50 delay | `61.7%` / `-21.0 s` | **`73.8%` / `-14.0 s`** | **`+12.1 pp` / `+7.0 s`** |
| Baseline Mean delay | `-13.4 s` | **`-4.1 s`** | **`+9.3 s`** |
| Intervention OTP | `64.3%` | **`72.3%`** | **`+8.0 pp`** |
| Bunching % / Overtakes | `0.0%` / `0` | `0.0%` / `0` | Unchanged |

*Known limitation:* On Zurich's small `n = 4/717` free-flow TomTom holdout lanes, overriding lane speeds did not lower holdout RMSE (`10.91` → `12.21 km/h`). More probes and multi-seed runs (`N ≥ 5`) are scoped for Level 2 in [GTFS_TRANSIT_SYNC.md](GTFS_TRANSIT_SYNC.md).

### Zurich 10×10 km Metro-Scale Pilot (CI run `52273327435`)
- **Result:** Built successfully in ~26 min using `--allow-large --backbone` (arterials + street tram only).
- **Size:** `88 MB` gzipped per arm (`176 MB` for A/B); cleanly stopped at the `8,000,000` record browser cap (`760` baseline / `766` intervention frames).
- **Decision:** Keep fast `~4 MB` corridor bundles on the public site (`43 MB` total for all 5 cities); offer `--backbone` for offline/Colab runs.

---

## 4. Security Controls

| Surface | Guardrail |
| :--- | :--- |
| **Web app architecture** | 100% static HTML/JS/CSS. Zero upload endpoints; files stay in browser memory. |
| **Bundle / XML parsing** | Hard caps: `8M` records, `500K` frames, `25K` lanes, `2,000` transit stops, `64` lines, `350 MB` FCD, `128 MB` `.net.xml`, `256 MB` / `20×` gzip expansion. |
| **GTFS ZIP ingestion** | `tools/gtfs_pt_sync.py` blocks non-HTTPS URLs, checks every redirect hop against private/loopback/link-local/reserved IPs (SSRF protection), rejects path traversal (`../`, leading `/`, `\`), and caps ZIP at `256 MiB`, member at `512 MiB`, total at `1 GiB`, ratio at `25×`. |
| **Secrets & API keys** | `TOMTOM_API_FREE` and `VITE_GOOGLE_MAPS_DEMO_KEY` live in GitHub repository secrets—never committed to source. The optional Maps Demo Key is a **no-billing sandbox key** (hard daily quota cap, HTTP-referrer restricted to the Pages origin) that falls back automatically to open vector tiles / Blueprint 3D when exhausted. |

---

## 5. Privacy & NDA Guidance

- No telemetry or analytics collect loaded user files or simulation contents.
- **Restricted / DOT / NDA networks:** Run [`tools/sumo_to_sumoviz.py`](../tools/sumo_to_sumoviz.py) offline on your local workstation and open the `.sumoviz` file locally. **Never upload confidential networks to Google Colab or public repositories.**

---

## 6. Third-Party Licenses & Attributions

- **Map data:** © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright) (ODbL)
- **Vector tiles & 3D buildings:** [OpenFreeMap](https://openfreemap.org/)
- **Traffic simulation:** [Eclipse SUMO](https://eclipse.dev/sumo/) (EPL-2.0)
- **Transit timetables:** ZVV / VBZ (CC0), MTA Manhattan buses
- **Speed probes:** TomTom Traffic API (via repository secret when calibrated)
- **Optional basemap:** Google Maps Platform (when toggled by user)
- **SUMO Lens code:** Apache-2.0
