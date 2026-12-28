# .sumoviz v1 Format and Viewer Controls

Reference moved from the README. Architecture context: [TDD](TDD.md).

## Frozen `.sumoviz` v1 Keeps Payloads Compact at 17 B/Record

Little-Endian Structure-of-Arrays (SoA) format matching [`src/core/sumoviz.ts`](src/core/sumoviz.ts) and [`tools/sumo_to_sumoviz.py`](tools/sumo_to_sumoviz.py) byte-for-byte (**16 B header + manifest + 17 B/record**):

| Section | Type / Alignment | Size | Notes |
| :--- | :--- | :--- | :--- |
| **Header** | `<4sHHII` | 16 B | `magic="SVIZ"`, `schemaVersion=1`, `flags` (bit 0 = hasNetwork), `manifestByteLen`, `frameCount` |
| **Manifest** | UTF-8 JSON + 4B zero-pad | `align4(manifestByteLen)` | `coordMode` (`"wgs84"` \| `"local_xy"`), `originLon`, `originLat`, `dt`, `duration`, `warmupSec`, `seedCount`, `freeFlowSpeedMps`, `haltingThresholdMps`, `vTypes`, optional `network.lanes` (max 25,000) |
| **`frameTimes`** | `float32[frameCount]` (4B) | `4 × F` B | Monotonic simulation timestamps (s) |
| **`frameOffsets`** | `uint32[frameCount + 1]` (4B) | `4 × (F+1)` B | Monotonic CSR offsets (`[0]=0`, `[F]=N`) |
| **`vehId`** | `uint32[N]` (4B) | `4 × N` B | Deterministic compact numeric agent ID |
| **`dxMeters`** | `float32[N]` (4B) | `4 × N` B | East offset in meters from `originLon` using exact WGS84 prime-vertical radius $R_N$ (`< 0.1 m` error over `10 km × 10 km`) |
| **`dyMeters`** | `float32[N]` (4B) | `4 × N` B | North offset in meters from `originLat` using exact WGS84 meridional radius $R_M$ (`< 0.1 m` error over `10 km × 10 km`) |
| **`headingU16`** | `uint16[N]` (2B) | `2 × N` B | Clockwise-from-North heading quantized (`round(normDeg / 360 * 65535)`) |
| **`speedU16`** | `uint16[N]` (2B) | `2 × N` B | Speed in cm/s quantized (`round(clamp(mps, 0, 655.35) * 100)`) |
| **`vType`** | `uint8[N]` + 4B zero-pad | `align4(N)` | **6 modular agent classes (`0..5`):** `0: car`, `1: bus`, `2: truck`, `3: bike`, `4: pedestrian` (`<person>`), `5: rail` (tram/train/metro/subway) |

**Agent geometry & legacy GLB path:** Modular low-poly meshes in [`src/render/vehicleMeshes.ts`](src/render/vehicleMeshes.ts) align their front-bumper origin (`local y = 0`) to Eclipse SUMO 1.18 defaults across all 6 classes, with a future P1/P2 adapter path to load custom GLB/OBJ assets from `v0-cesium-legacy/frontend/public/glbs/` (`YS_Car.glb`, `YS_Bus.glb`, `YS_Train.glb`, `YS_Human.glb`, `YS_Drone.glb`, `YS_VTOL.glb`).

**Honest 10 km × 10 km / 1M-vehicle city-scale math:** `100,000` agent-steps ≈ **1.7 MB** SoA. Browser hard caps: **`MAX_RECORDS = 8,000,000` (~136 MB SoA)**, **`500,000` frames**, **`350 MB` raw `.fcd.xml`**, **`128 MB` `.net.xml`**, and **`256 MB` / `20×` gzip** expansion limit. A full city-scale `1,000,000 vehicles × 3,600 s` (1 Hz) run produces **`3.6 billion` records (~61.2 GB SoA)**—and even `5,000 vehicles × 3,600 s` reaches `18M` records (~`306 MB` SoA)—exceeding browser tab RAM. To keep `10 km × 10 km` city runs smooth at **60 fps**, use Colab or the local CLI for **time-windowing, temporal/spatial subsampling (`--max-records`, `--step-length`), or OD/corridor slicing** before loading into the browser.

---

## Keyboard Shortcuts Match Live Controls One-for-One

| Key | Action |
| :--- | :--- |
| `Space` | Play / Pause simulation |
| `←` / `→` | Step backward / forward one frame (`Shift` jumps ±10 s) |
| `[` / `]` | Decrease / increase playback speed (`0.5×`–`8×`) |
| `1` / `2` | Switch `Control (A)` / `Exp (B)` scenario |
| `C` | Toggle color encoding (`Speed` ↔ `Class`) |
| `T` | Cycle theme (`Paper 3D` → `Slate 3D` → `Blueprint 3D`) |
| `E` | Open Export Clip Studio |
| `L` | Open Load Data modal |
| `W` | Toggle OSM Area Wizard drawer |
| `I` | Toggle A/B KPI Scorecard drawer |
| `R` | Reset camera to corridor framing |
| `Esc` | Close active modal (or open drawer) |

*(Focus outlines are always visible via `:focus-visible`, and interactive map dragging cancels auto-orbit immediately.)*

---

