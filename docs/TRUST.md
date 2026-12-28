# Trust: Validation, Security, Privacy

## What we claim, and what we do not
| We claim | We do not claim |
| :--- | :--- |
| The viewer shows exactly what SUMO produced | That a sample is a validated model of its city |
| Scorecards compare A and B on the same demand and seed | Statistical significance from one seed |
| Calibration error against held-out TomTom lanes is reported | That the model matches observed traffic city-wide |

Every bundle records its source: seed count, calibration split, RMSE/MAE, GTFS feed, service date and window.

## Validation (measured, Zurich, Wednesday 07:30–08:30, 1 seed, directional)
- 0 SUMO collision warnings in both arms.
- 188 of 338 timetable trips matched to the network (others rejected: no stop match, disconnected route, single stop).
- Schedule adherence: on-time 74.4% (baseline) / 72.3% (intervention); mean delay −4.1 s / −12.6 s; 0 overtakes; 0% bunching.
- TomTom: only 4 of 717 motorised lanes had a matching probe, so calibration error is indicative only.

Next (Level 2): at least 5 seeds with confidence intervals, a held-out corridor, and a transit-speed calibration. Details in [GTFS_TRANSIT_SYNC](GTFS_TRANSIT_SYNC.md).

## Security
- Static site; no upload endpoint; files are parsed in the browser.
- Parsers enforce size and ratio caps (`.sumoviz`, `.net.xml`, FCD, ZIP).
- GTFS download: HTTPS only, redirect hops checked against private/loopback/link-local addresses, ZIP path-traversal and compression-bomb limits.
- API keys (TomTom, Maps demo key) are repository secrets. They are never committed. The Maps demo key is a demo key with quota limits; if it fails, the viewer falls back to open basemaps.

## Privacy
- No analytics on user data. Loaded files stay in the tab.
- Restricted networks: use the local CLI; never upload them to Colab.
- Samples use public data only (OSM, public timetables, aggregated speed probes).

## Third-party terms
OSM (ODbL), SUMO (EPL-2.0), OpenFreeMap, VBZ GTFS (CC0), MTA GTFS, TomTom API terms, Google Maps Platform terms for the optional basemap.
