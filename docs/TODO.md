# Roadmap & TODO (Next Steps)

**Rule:** One owner hat per item, concrete exit criteria, zero vague backlog fluff. Current baseline: `main` at `be98df9` (live at https://safadiyazan.github.io/sumo-lens/).

---

## P0 — Close Open `/xfn` Evidence Gaps

| Item | Owner Hat | Exit Criteria | Status |
| :--- | :---: | :--- | :---: |
| **Multi-seed statistical validation (`N ≥ 5`)** on Zurich Wed AM peak + Level-0 `randomTrips.py` comparison | `/sci` | Add mean ± 95% CI table (OTP, P50/P90 delay, RMSE) to [GTFS_TRANSIT_SYNC.md](GTFS_TRANSIT_SYNC.md) and [TRUST.md](TRUST.md) | Open |
| **Initial user validation (`n = 3–5` sessions)** using the 30-min script in [UXR.md](UXR.md) | `/uxr` | Log real task completion times (`H1`–`H5`), top 3 friction points, and replace unvalidated assumptions in [UXR.md](UXR.md) & [PROPOSAL.md](PROPOSAL.md) §1 | Open |
| **Expand TomTom calibration coverage** beyond `n = 4/717` matched lanes on Zurich | `/sci` + `/swe` | Increase matched motorized lanes (wider probe budget / better heading tolerance) and verify holdout RMSE improves over uncalibrated baseline | Open |

---

## P1 — Transit Realism & Viewer Clarity

| Item | Owner Hat | Exit Criteria | Status |
| :--- | :---: | :--- | :---: |
| **Transit Signal Priority (TSP) via `e1Detector` / actuated TLS** | `/tl` + `/swe` | Add upstream PT detectors on dedicated tram/bus approaches so GTFS vehicles hold/extend green in `sumo_osm_wizard.py`; re-benchmark OTP vs Baseline | Open |
| **Visual conflict-highlight / PT-only toggle** in viewer | `/uxd` + `/swe` | Optional toggle to isolate tram/bus or flag 3D footprints `< 1 m` apart, distinguishing visual interpolation from SUMO's `0` collision warnings | Open |
| **GTFS feeds for London, Haifa, and Rio** | `/swe` + `/partner` | Add verified public HTTPS feeds (e.g., TfL, Israel MOT, Rio SMTR) and test `tripsMatched > 0` in [build-city-samples.yml](../.github/workflows/build-city-samples.yml) | Open |
| **Custom GLB/OBJ vehicle adapter** | `/swe` | Optional loader for legacy assets from `v0-cesium-legacy/frontend/public/glbs/` while keeping lightweight procedural meshes as default | Open |

---

## P2 — Scale & Polish

| Item | Owner Hat | Exit Criteria | Status |
| :--- | :---: | :--- | :---: |
| **Metro-scale (10×10 km) streaming / windowing** | `/tl` | Add time-windowed chunk loading or spatial slicing in CLI/Colab so `88 MB`+ runs stay smooth in browser RAM without hitting the `8M` record cap | Open |
| **Automated regression check on all 5 city bundles** | `/qa` + `/sre` | CI smoke check verifying all 5 `*-baseline.sumoviz` / `*-intervention.sumoviz` pairs decode, pair cleanly, and stay under the Pages size budget | Open |
| **External release polish** | `/pmm` | Short 60 s demo GIF/clip + conference-ready one-pager linked from [README.md](../README.md) | Open |
| **Upgrade GitHub Actions to Node 24** | `/sre` | Bump `actions/checkout`, `setup-node`, `setup-python`, `upload-artifact` to clear runner deprecation warnings | Open |

---

## Completed Milestones (Reference)
- [x] Static zero-backend WebGL viewer + `.sumoviz` v1 format (17 B/record) — [FORMAT.md](FORMAT.md)
- [x] Coupled GTFS-to-SUMO compiler, security guards & adherence scorecard — [GTFS_TRANSIT_SYNC.md](GTFS_TRANSIT_SYNC.md)
- [x] Low-hanging PT tuning (`jmIgnoreKeepClearTime="-1"`, `speedFactor`, `1.0 s` FCD): Zurich Baseline OTP `65.2% → 74.4%`, `0` collisions
- [x] Five-city sample picker (Zurich, NYC, London, Haifa, Rio) live on GitHub Pages (`43 MB` total)
- [x] Documentation suite (`README.md` + 8 supporting docs) reviewed with `/xfn` (`be98df9`)
