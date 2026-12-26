# GTFS-to-SUMO Coupled Public Transit Sync

**Status:** Level 1 Shipped (CLI + Converter + CI + Colab + `.sumoviz` v1 + Inspector UI)  
**Lead Role:** `/sci` (Traffic Theory, Evidence & Causality) with `/xfn` Core & Extended Partners  
**Target Case Study:** Zurich HB / Bahnhofstrasse — Wednesday AM Peak (`2027-01-13`, `07:30–08:30`, ZVV / VBZ CC0)

---

## 1. BLUF & Decision Summary

**Bottom Line:** Do **not** replay public transit (GTFS) kinematically on top of simulated cars. Ship **SUMO-native schedule-coupled public transit** (`<busStop>` + `duarouter --vtype-output` + `<stop arrival="..." until="..." duration="..."/>` + `--stop-output`). This preserves collision-free Krauss car-following, junction right-of-way, and valid A/B signal-control causality at **zero extra Python dependencies** (`stdlib` only).

**Decider Call (`/pm`):** Selected **Option B (SUMO-Native Schedule-Coupled PT)** over **Option A (Kinematic GTFS Overlay)** and **Option C (TraCI Closed-Loop Speed Forcing)**.

**Falsifiable Hypothesis:**
> *If* we replace synthetic `randomTrips.py` bus and tram demand with directionally snapped, `duarouter`-validated GTFS static schedules on Zurich HB's Wednesday AM Peak (`2027-01-13`, `07:30–08:30`), *then* transit agents experience **0 GTFS collisions**, achieve **≥ 30% connected trip coverage** with **≤ 10 m mean stop-snap error**, and produce **measurably distinct stop-adherence deltas** (`OTP`, `P50/P90`, `Headway CV`, `Bunching %`) between Fixed-Time and Actuated signal control under identical timetable and background demand.

**Measured Result (Real Zurich Wednesday AM Peak Stress Run, `period=0.95`, `seed=42`, `[1 seed, no CI — directional only]`):**
- **Matched trips:** `188 / 338` (`55.6%`; `143` tram + `42–44` bus) across `64` directional stops (`meanStopSnapDistM = 5.03 m`)
- **Transit safety:** **`0` GTFS tram or bus collisions** across all `188` trips (`730`–`739` stop events)
- **Overall adherence delta (Fixed-Time → Actuated; Level-1 per-arm totals, shared-stop intersection evaluator shipped for all future runs):** `OTP` `63.4% → 63.6%`, `P90` delay **`+77.0 s → +16.7 s` (`-60.3 s`)**, mean delay **`+11.5 s → -0.4 s`**, `Headway CV` **`0.098 → 0.070`**, `Bunching` **`1.2% → 0.0%`**
- **Mixed-traffic bus delta:** `OTP` **`64.2% → 73.7%` (`+9.5 pp`)**, `P50` **`+36.5 s → +1.0 s`**, `P90` **`+600.3 s → +498.6 s`** (Line 46: `57.7% → 80.8%`, `+23.1 pp`)
- **Network-wide stress trade-off (disclosed transparently):** Under the heavy `period=0.95` stress load, all-agent post-warmup mean speed (incl. pedestrians) moved `2.58 → 2.20 km/h` (`-0.38 km/h`), halted share moved `74.5% → 77.3%` (`+2.8 pp`), and background car/bike insertion-spillback warnings moved `5 → 11` (`9` actual collisions + `2` `tlLogic` advisories on diagnostic re-run). Production `calibrate-zurich.yml` runs `--demand medium` (`period=2.4`).

---

## 2. First-Principles Physics & Causality Analysis (`/sci` Lead)

### 2.1 Why Kinematic GTFS Replay Fails Microscopic Simulation
A naive client-side overlay that interpolates bus/tram positions directly from GTFS `shapes.txt` and `stop_times.txt` on top of SUMO FCD trajectories violates three fundamental invariants of microscopic traffic theory:

1. **Car-Following & Collision Invariant Broken:** Under SUMO's Krauss safe-speed model, a following vehicle $i$ maintains gap $g_i(t) \ge v_i \tau + \frac{v_i^2 - v_{i-1}^2}{2 b}$. A kinematically overlaid bus or tram is invisible to SUMO's road graph, so cars drive straight through buses (*ghost pass-throughs*), stop behind empty asphalt, or turn across an oncoming 24 m tram.
2. **A/B Counterfactual Leakage:** Evaluating Fixed-Time vs. Actuated traffic signals requires transit delays to emerge *endogenously* from queues, signal greens, and turning conflicts. A hardcoded timetable overlay freezes transit travel time regardless of signal policy, forcing `ΔOTP ≡ 0` by construction and making the scorecard scientifically worthless.
3. **Emergent Bunching Destroyed:** Real bus/tram bunching is a positive-feedback instability: a slightly delayed vehicle encounters more waiting passengers/red phases, slows further, and lets the trailing vehicle catch up. Coupling GTFS *schedules* as constraints inside SUMO preserves this instability organically.

### 2.2 How Schedule Holding Works in SUMO
Each coupled stop compiles into:

```xml
<stop busStop="gtfs_bus_..." arrival="120.0" until="138.0" duration="18.0"/>
```

- **Early arrival** ($t_{\text{arr}} < \text{arrival}$ or $t_{\text{arr}} + d_{\min} < \text{until}$): the vehicle dwells at the curb/platform and **holds until `until`**, preventing schedule running-ahead *after* the stop.
- **Late arrival** ($t_{\text{arr}} + d_{\min} \ge \text{until}$): the vehicle serves its minimum dwell `duration` ($d_{\min} = \text{clamp}(t_{\text{dep}}^{\text{sched}} - t_{\text{arr}}^{\text{sched}},\, 10\text{s},\, 60\text{s})$) and departs late, propagating delay downstream and potentially bunching behind or ahead of neighboring trips.
- **Shared-demand symmetry:** Both A/B arms execute identical `routes_*.rou.xml` + `gtfs_pt_routes.rou.xml` + `gtfs_pt_stops.add.xml` + `seed`, with lane-ID & length parity asserted via `verify_gtfs_stop_lanes_parity()` before running `net_actuated`. Only the signal controller (`static` vs. `actuated`) changes.

---

## 3. Five-Phase `/xfn` Design Sprint Synthesis

### Phase 1 — Map (Cross-Functional Risk Register)

| Hat | Core Risk | Mitigation Shipped |
|---|---|---|
| `/sci` | Early arrivals from uncalibrated tram speed, unequal stop sets, overtakes dropped from bunching, single-seed noise | `singleSeedWarning: true`, retain `h == 0` & count `h < 0` overtakes, `compare_paired_gtfs_stop_outputs()` intersection check, explicit BLUF stress-load disclosure |
| `/tl` | `duarouter` `line=` drop & `<vType>` clash; `allow="all"` false dedicated bonus; `net_base`/`net_intv` drift; unindexed snapping | Omit `line=`, pass `--vtype-output`, `timeout=180`, fix `allow="all"`, `verify_gtfs_stop_lanes_parity()`, `100 m` spatial grid index |
| `/swe` | Missing `pandas`/`sumolib` in CI; `"transit": null` `TypeError`; unbounded manifest arrays | Pure Python 3.10+ `stdlib`, early null/object guards, `MAX_TRANSIT_STOPS=2000`, `MAX_TRANSIT_LINES=64`, cross-field invariants, 100% CI-safe unit tests |
| `/uxd` | Color collision between tram stops and signal dots; deuteranopia collapse; missing legend/tooltips/`-0.0 pp` rounding | Cobalt/Sky Blue diamond (`PolygonLayer`) for tram vs. Amber/Gold circle (`ScatterplotLayer`) for bus, pickable tooltips, legend row, `formatTransitScorecard`, `aria-live="polite"` |
| `/sec` | SSRF / HTTPS redirect downgrade, ZIP bombs, embedded `\`, spoofed ZIP headers | `_SafeHttpsRedirectHandler` + public-IP DNS check per hop, `_BoundedZipStream`, backslash rejection, `256 MiB` ZIP / `512 MiB` member / `1 GiB` total / `25×` ratio caps |
| `/qa` | Duplicate bus/tram demand; silent `sumocfg` or missing-file skips; missing workflow assertions | Symmetric `skip_classes={"bus", "rail"}`, `FileNotFoundError` on missing `--stop-output`, `ValueError` on partial converter args, `calibrate-zurich.yml` asserts `manifest.transit` |

### Phase 2 — Sketch (Quantified Options & Crossover Rule)

| Dimension | Option A: Kinematic GTFS Overlay | Option B: SUMO-Native Schedule-Coupled *(Selected)* | Option C: TraCI Closed-Loop Control |
|---|---:|---:|---:|
| **Collision & car-following integrity** | Broken (ghost pass-throughs) | **Exact** (Krauss + junction RoW) | Exact if guarded |
| **A/B signal causality** | Invalid (`ΔOTP ≡ 0`) | **Valid** (emergent delay & bunching) | Confounded if speed forced |
| **Extra Python dependencies** | `0` (JS only) | **`0`** (`stdlib` + `sumo`/`duarouter`) | `traci` daemon + socket loop |
| **Compile / setup overhead (1h Zurich)** | `< 1 s` | `~5 s` (`duarouter` + XML stream) | `~10 s` + IPC |
| **Per-step simulation overhead** | `0 ms` | **`0 ms`** (native C++ kernel) | `~2–8 ms/step` (`14–58 s` / 1h @ `0.5 s`) |
| **Code footprint (LOC)** | `~350` JS | `~1,150` Python + `~300` TS | `~2,000+` Python + IPC harness |

**Numeric Crossover Rule to Adopt Option C (TraCI):** Move to TraCI only when a study explicitly requires **active Transit Signal Priority (TSP) actuation** or **dynamic passenger-load dwell feedback** (APC), *or* when early-arrival OTP breaches remain `> 15%` after Level-2 static `speedFactor` calibration.

### One-Way vs. Two-Way Doors

| Door Type | Artifacts | Implication |
|---|---|---|
| **One-Way (hard to reverse)** | `.sumoviz` v1 `manifest.transit` & `network.transitStops` schema, `couplingMode: "sumo_schedule_coupled"`, hashed `gtfs_<mode>_<id>_<octant>` stop IDs | Strictly validated in `decodeSumoVizSync()`; additive-only optional fields preserve backward compatibility |
| **Two-Way (cheap to tune)** | Snapping score weights (`-12`, `-8`, `-6`, `-4`), radius caps (`45 m` / `35 m`), `depart_sec` lead (`8 s`), UI scorecard copy & marker colors | Tunable behind unit tests without breaking stored `.sumoviz` bundles |

### 1× vs. 10× Scale & Resource Budget

| Stage | 1× (Zurich HB: `1,436` lanes, `338` trips) | 10× (Citywide: `~25,000` lanes, `~3,500` trips) | Bound / Guard |
|---|---:|---:|---|
| Spatial stop snapping | `O(local cells)` `< 50 ms` | `O(local cells)` `< 1 s` | `100 m` grid index (`_build_lane_grid`) |
| `shapes.txt` / `stop_times.txt` streaming | `~2 s`, `< 40 MB` RAM | `~8 s`, `< 150 MB` RAM | Filtered to active `shape_id`s + `_BoundedZipStream` |
| `duarouter` compilation | `~3 s` | `~45–90 s` | `timeout=180 s` hard cap |
| Manifest UI arrays | `64` stops, `12` lines | `<= 500` stops, `<= 12` lines | `MAX_TRANSIT_STOPS=2000`, `MAX_TRANSIT_LINES=64` |

### Phase 3 — Decide (Sharp Call + Preserved Dissent)
- **Call:** Ship **Option B** end-to-end as Level 1 (`tools/gtfs_pt_sync.py` + `sumo_osm_wizard.py` + `sumo_to_sumoviz.py` + `.sumoviz` v1 + UI + CI + Colab).
- **Preserved Dissent (`/sci`):** Static GTFS represents *scheduled* arrival times, not observed AVL trajectories or APC passenger loads. On dedicated tracks, SUMO trams (`maxSpeed = 13.89 m/s`) arrive earlier than VBZ's buffered urban schedule, pushing some stops below `-30 s`. We preserve this finding transparently rather than hiding it behind offsets, and slate multi-seed `N ≥ 5` power runs, Level-0 `randomTrips.py` comparison, 15-min decay buckets, and tram `speedFactor` calibration for Level 2.

### Phase 4 — Prototype (Architecture & Dataflow)

```mermaid
flowchart LR
  GTFS["GTFS Static ZIP (HTTPS / Local)"] --> Sync["gtfs_pt_sync.py (stdlib + 100m grid)"]
  OSM["OSM Area + netconvert (keep-ptstops)"] --> Sync
  Sync --> Stops["gtfs_pt_stops.add.xml (clamped busStop)"]
  Sync --> Dua["duarouter (--vtype-output, no line=)"]
  Dua --> Routes["gtfs_pt_routes.rou.xml (veh only)"]
  Sync --> Meta["gtfs_schedule_meta.json"]
  Stops --> Parity["verify_gtfs_stop_lanes_parity"]
  Parity --> Sumo["SUMO 1.18/1.21 (Static vs Actuated)"]
  Routes --> Sumo
  BG["randomTrips (car, truck, bike, ped)"] --> Sumo
  Sumo --> FCD["fcd.xml + --stop-output XML"]
  FCD --> Conv["sumo_to_sumoviz.py (evaluate adherence)"]
  Meta --> Conv
  Conv --> Viz[".sumoviz v1 (manifest.transit + transitStops)"]
  Viz --> UI["CVD-Safe Stop Markers + Inspector Scorecard"]
```

Key implementation notes:
- `tools/gtfs_pt_sync.py` streams `stop_times.txt` and **only needed `shape_id` entries** from `shapes.txt` through `_BoundedZipStream`, snaps via a `100 m` spatial grid, checks OSM `ptstop` span proximity (`±20 m`), and hashes stop IDs > `20` chars.
- `classify_gtfs_mode()` accepts standard and extended GTFS `route_type` codes: `tram` (`0`, `900–906`) and `bus`/trolleybus (`3`, `700–716`, `800`); heavy rail, subway, and ferry are excluded.
- `resolve_active_services()` evaluates `calendar.txt` + `calendar_dates.txt` (`exception_type` `1`/`2`), falling back explicitly to the first regular Wednesday when a date falls outside feed validity.
- `duarouter` runs with `--vtype-output`, `timeout=180`, and **without** `line=` on `<trip>` elements; `_parse_surviving_route_stops()` records only the exact `<stop>` visits `duarouter` retained.

### Phase 5 — Validate (Real Zurich Wednesday AM Peak Benchmark)

**Run Configuration:** Open Data Zürich ZVV / VBZ 2027 GTFS (`cc-zero`), Wednesday `2027-01-13`, `07:30–08:30`, bbox `8.5345,47.3720,8.5455,47.3795`, `vehicles=car,bus,truck,bike,pedestrian,rail` (`bus`/`rail` replaced by GTFS), `end=3600 s`, `step-length=2.0 s` (physics `0.5 s`), `warmup=60 s`, `seed=42` (`1 seed`), heavy stress background load `period=0.95`. *(Note: `calibrate-zurich.yml` runs `--demand medium` [`period=2.4`] combined with TomTom calibration; Level-1 per-arm metrics below predate the newly shipped `compare_paired_gtfs_stop_outputs()` printout and are labeled accordingly.)*

#### Coverage, Snapping & Integrity
| Metric | Value | Notes |
|---|---:|---|
| Active ZVV feed services (`2027-01-13`) | `236` | Out of `736` rows (`357` base Wednesday services pre-exceptions) |
| Candidate multi-stop GTFS trips in window | `338` | Strictly inside `[07:30, 08:30]` after `arr_s` windowing |
| **Matched & routed trips (`duarouter`)** | **`188` (`55.6%`)** | Exceeds `30%` pass threshold (`143` tram + `42–44` bus observed) |
| Rejections: `singleStopOnly` / `noStopMatch` / `disconnectedRoute` | `37` / `82` / `68` | Driven by cordon edge stops and truncated OSM tram stubs |
| Directional `<busStop>` markers | `64` | Identical across both `net_static` and `net_actuated` (`1,436` lanes) |
| Mean stop-to-lane snap distance | **`5.03 m`** | Over surviving stops only |
| **GTFS tram / bus collisions** | **`0` / `0`** | Zero transit collisions across both arms (`730`–`739` stop events) |
| Background car/bike collision warnings (heavy `period=0.95`) | `5` Base / `11` Intv* | *Follow-up diagnostic (`task-2096`) logged `9` actual collisions (`1` bike insertion at `t=3130 s`, `8` car spillback on `146977155#0_2`, `7` at `stage=insertion`) + `2` pre-existing `tlLogic` advisory strings |

#### Paired A/B Schedule Adherence (`Fixed-Time` vs. `Actuated`, 1 Seed)
| Metric | Baseline (Fixed-Time) | Intervention (Actuated) | Delta (`Intv - Base`) |
|---|---:|---:|---:|
| Bundle size (gz / raw SoA) | `6.36 MB` / `31.72 MB` | `6.11 MB` / `34.06 MB` | `-0.25 MB` gz |
| Unique agents (all modes) | `4,991` (`2,463 car, 42 bus, 347 truck, 730 bike, 1,266 ped, 143 rail`) | `4,867` (`2,367 car, 44 bus, 324 truck, 723 bike, 1,266 ped, 143 rail`) | `-124` |
| Peak active agents / post-warmup steps | `1,980` / `1,839,233` | `2,063` / `1,977,000` | `+83` / `+137,767` |
| All-agent mean speed (incl. pedestrians) | `2.58 km/h` (`74.5%` halted) | `2.20 km/h` (`77.3%` halted) | `-0.38 km/h` *(heavy spillback)* |
| Stop events observed (`≥ 60 s` warmup) | `730` | `739` | `+9` |
| **Overall OTP (`[-30 s, +120 s]`)** | `63.4%` | `63.6%` | `+0.2 pp` |
| Overall Delay P50 / Mean | `-16.5 s` / `+11.5 s` | `-20.5 s` / `-0.4 s` | `-4.0 s` / `-11.9 s` |
| **Overall Delay P90** | **`+77.0 s`** | **`+16.7 s`** | **`-60.3 s`** |
| **Headway CV / Bunching %** | `0.098` / `1.2%` | **`0.070` / `0.0%`** | `-0.028` / `-1.2 pp` |
| **Tram (`143` trips):** OTP / P50 / P90 | `63.3%` / `-20.5 s` / `+11.4 s` | `62.0%` / `-21.0 s` / `+8.0 s` | `-1.3 pp` / `-0.5 s` / `-3.4 s` |
| **Bus (`42` → `44` trips):** OTP / P50 / P90 | `64.2%` / `+36.5 s` / `+600.3 s` | **`73.7%` / `+1.0 s` / `+498.6 s`** | **`+9.5 pp` / `-35.5 s` / `-101.7 s`** |
| Top bus line — **Line 46** OTP / P50 | `57.7%` / `+35.2 s` (`52` stops) | **`80.8%` / `-4.5 s` (`52` stops)** | **`+23.1 pp` / `-39.7 s`** |

#### Key Interpretation & Caveats
- **Why Bus improved dramatically while Tram P50 stayed negative:** Mixed-traffic buses (lines `46`, `31`) share congested arterial queues around Central and Bahnhofquai, so actuated green extension cuts P50 from `+36.5 s → +1.0 s` and trims P90 by `101.7 s`. Dedicated-track trams (`132/132` dedicated tram lanes in Zurich HB) are largely insulated from car queues; with `maxSpeed = 13.89 m/s` (`50 km/h`) and no real passenger dwell variance, trams run *ahead* of VBZ's buffered urban schedule (`P50 ≈ -21 s`), causing some stops to breach the `-30 s` early threshold of OTP (e.g., Tram 3 `P50 = -33.0 s`, Tram 6 `P50 = -29.0 s`). Because `<stop until=...>` holds *departure* rather than pacing *approach speed*, those early arrivals appear honestly in the scorecard and define a clear Level-2 calibration target.
- **Explicit Limits:** Single random seed (`singleSeedWarning: true`, no confidence interval); cordon truncation at bbox borders (trips shorter than 2 stops inside the bbox are dropped); zero automatic passenger counting (APC) boarding demand; and heavy `period=0.95` stress load creates severe background car spillback unrelated to GTFS.

---

## 4. Mathematical Formulation

### 4.1 Directional Stop-to-Lane Snapping
For a GTFS stop at local coordinates $(s_x, s_y)$ with travel-direction unit tangent $\mathbf{u} = (u_x, u_y)$ (derived from nearest `shapes.txt` segment, falling back to consecutive stop chord), each candidate non-internal SUMO lane $\ell$ permitting the stop's `vClass` (`tram` or `bus`) with length $L_\ell \ge 10\text{ m}$ is evaluated via Euclidean projection distance $d_\ell$, along-lane coordinate $p_\ell$, and lane tangent $\mathbf{v}_\ell$:

$$\text{Reject if } d_\ell > R_m \quad \text{or} \quad \mathbf{u} \cdot \mathbf{v}_\ell < 0.45$$

where $R_{\text{tram}} = 45\text{ m}$ and $R_{\text{bus}} = 35\text{ m}$. Surviving candidates minimize:

$$J(\ell) = d_\ell - 12 (\mathbf{u} \cdot \mathbf{v}_\ell) - 8\,\mathbb{I}[\ell \in \text{OSM}_{\text{ptstop}}] - 6\,\mathbb{I}[\text{dedicated}(\ell)] - 4\,\mathbb{I}[L_\ell \ge 22\text{ m}]$$

The emitted `<busStop friendlyPos="true">` span $[s_{\text{start}}, s_{\text{end}}]$ is centered on $p_\ell$ with half-width $h = \min(0.45 L_\ell,\, 11\text{ m [tram] or } 8\text{ m [bus]})$ and clamped strictly to $[0, L_\ell]$.

### 4.2 Schedule-Adherence Metrics (`evaluate_gtfs_stop_output`)
For each post-warmup observed `<stopinfo>` event $(i, s)$ matching scheduled arrival $t^{\text{sched}}_{i,s} \ge t_{\text{warmup}}$:
- **Arrival delay:** $d_{i,s} = t^{\text{started}}_{i,s} - t^{\text{sched}}_{i,s}$ (seconds; negative = early, positive = late).
- **On-Time Performance (`OTP`):** fraction of stops satisfying $-30\text{ s} \le d_{i,s} \le +120\text{ s}$, reported as a percentage.
- **Headway Coefficient of Variation (`headwayCvMean`):** mean of $s_h / \bar{h}$ across `(busStop, line)` groups with $\ge 3$ observed departures (`ended`).
- **Bunching %:** share of consecutive scheduled-headway pairs with $h_{\text{sched}} \ge 60\text{ s}$ where $h_{\text{act}} < 0.50\, h_{\text{sched}}$.

---

## 5. `.sumoviz` v1 Contract, Security Guards & Usage

### 5.1 Optional Manifest Additions (Backward Compatible)
Existing `.sumoviz` v1 bundles without transit data remain 100% valid.
- `manifest.network.transitStops?: Array<{ id, name, dx, dy, mode: "tram" | "bus" }>` (capped at `500` stops).
- `manifest.transit?: { source, feedName, serviceDate, windowStart, windowEnd, couplingMode: "sumo_schedule_coupled", tripsInWindow, tripsMatched, tripsRejected?, stopsObserved, onTimePct, delayP50Sec, delayP90Sec, meanDelaySec, headwayCvMean, bunchingPct, meanStopSnapDistM, byMode: { tram, bus }, lines: [...<=12], singleSeedWarning? }`.
- `decodeSumoVizSync()` in `src/core/sumoviz.ts` enforces strict type, range (`0 <= onTimePct, bunchingPct <= 100`, non-negative integer counts, finite coordinates/delays), and exact `couplingMode === "sumo_schedule_coupled"` checks.

### 5.2 Security & Resource Caps (`tools/gtfs_pt_sync.py`)
- `fetch_gtfs_zip()`: `https://` only with `_SafeHttpsRedirectHandler` blocking private/loopback/link-local/reserved IPs on every redirect hop, verifies `PK\x03\x04` ZIP magic, caps download at `256 MiB`, unlinks partial files on error.
- `_is_unsafe_zip_path()` / `_validate_zip_archive()` / `_BoundedZipStream`: rejects leading `/`, any `\`, and `..` traversal paths; caps member size at `512 MiB`, cumulative archive size at `1 GiB`, and enforces `25×` max compression ratio both on headers and actual streamed bytes read.
- XML reads (`net.xml`, `ptstops`, `--stop-output`) reuse `_open_xml_safe()` (`<!DOCTYPE>` / `<!ENTITY>` XXE guard) with `elem.clear()` + `root.clear()`; `duarouter` enforces `timeout=180 s`.

### 5.3 CLI, Colab & CI Usage

```bash
# Local CLI — Zurich Wednesday AM Peak paired A/B with coupled VBZ GTFS
python3 tools/sumo_osm_wizard.py \
  --bbox=8.5345,47.3720,8.5455,47.3795 \
  --vehicles car,bus,truck,bike,pedestrian,rail \
  --demand medium --end 3600 --step-length 2.0 --warmup 60 --seed 42 \
  --name "Zurich, Switzerland — 1h Peak (Real OSM)" \
  --ab-compare \
  --gtfs zurich-vbz \
  --gtfs-date 2027-01-13 \
  --gtfs-start 07:30:00 \
  --gzip -o public/samples/zurich.sumoviz
```

- **Colab (`colab/sumo_runner.ipynb`):** Step 3 exposes `GTFS_FEED` (`""` or `"zurich-vbz"` or custom `https://` URL), `GTFS_DATE` (`2027-01-13`), and `GTFS_START` (`07:30:00`).
- **GitHub Actions (`.github/workflows/calibrate-zurich.yml`):** Combines `TOMTOM_API_FREE` speed/closure calibration with Wednesday AM Peak VBZ GTFS (`gtfs_url`, `gtfs_date`, `gtfs_start` dispatch inputs).

---

## 6. Baseline Ladder, Power Plan, Kill Criteria & Next Steps

| Level | Description | Status |
|---|---|---|
| **Level 0** | Synthetic `randomTrips.py` bus/tram demand (no timetable, no stops) | Replaced when `--gtfs` is enabled *(paired Level-0 quantitative benchmark scheduled in Level 2)* |
| **Level 1** | Zero-dependency schedule-coupled static GTFS + `<busStop>` + `--stop-output` scorecard + paired stop-intersection evaluator + lane-parity check | **Shipped** (`55.6%` match, `5.03 m` snap, `0` GTFS col) |
| **Level 2** | Urban tram `speedFactor` calibration (eliminate `< -30 s` early arrivals), holdout-corridor weight check, 15-min time-bucket spillback audit, multi-seed (`N ≥ 5`) bootstrap CIs, GTFS-RT live delays / APC dwell, and TraCI TSP priority | Planned |

**Statistical Power & MDE Plan (Level 2):** At `1` seed, directional deltas carry no confidence interval. For a paired `N = 5` (or `N = 10`) seed sweep over identical timetables, assuming cross-seed paired SD $\sigma_{\Delta} \approx 2.5\text{ pp}$ for corridor OTP ($\alpha = 0.05$, power $0.80$), the minimum detectable effect (MDE) drops to $\approx 3.9\text{ pp}$ at `N = 5` and $\approx 2.5\text{ pp}$ at `N = 10`. Until multi-seed runs are executed, single-seed deltas display `1 seed · no CI`.

**Kill / Rollback Criteria:**
- Abort GTFS replacement and fall back to synthetic PT automatically if `tripsMatched === 0`.
- Re-open design if a representative urban corridor falls below **`30%` matched trips**, exhibits **`> 0` GTFS transit collisions**, or fails `verify_gtfs_stop_lanes_parity()` between `net_static` and `net_actuated`.
