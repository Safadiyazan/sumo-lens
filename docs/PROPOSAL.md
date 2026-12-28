# Proposal: SUMO Lens

## TL;DR
Make a SUMO result persuasive in two minutes, with no server and no upload. If researchers, engineers and city staff can show a real-map 3D A/B result without a graphics specialist, more good traffic ideas get adopted.

## Problem
SUMO output is XML and tables. Decision makers need a picture they trust. Today this takes days of custom work, or a heavy desktop tool, or sending restricted data to a third party.

## Hypothesis (falsifiable)
If a user can go from a SUMO run to a shareable A/B clip in under 5 minutes, then the share of runs that reach a stakeholder in visual form rises, because the cost drops from days to minutes.

## Users and use cases
| User | Use case | Success looks like |
| :--- | :--- | :--- |
| Researcher | Show a signal-control or demand result at a conference or in a grant brief | Clip made in minutes; calibration error shown on the slide |
| Traffic engineer | Compare current vs. proposed signal plan or transit priority | Clear delay and speed delta, same seed |
| City or agency staff | Brief a council on a corridor change | One link, no install |
| Student or educator | Teach what signals and transit do to flow | Opens in a browser; free |

## Goals
1. Load a SUMO run and play it in 3D on a real map in under 10 seconds for a 1-hour, ~5K-agent scenario.
2. Paired A/B with an honest scorecard.
3. Real data on ramp: OSM, GTFS timetables, TomTom speeds.
4. No server, no account, data stays local.

## Non-goals
- Not a simulator. SUMO runs elsewhere (CLI, Colab).
- Not a calibration product. We report calibration error; we do not claim a validated city model.
- Not a replacement for desktop GUI debugging of every vehicle rule.

## Alternatives considered
| Option | Why not |
| :--- | :--- |
| SUMO's built-in GUI | Great for debugging, weak for sharing; needs install |
| Heavy 3D globe stack (the earlier Cesium-SUMO) | Token, Node and server setup per user; hard to share |
| Server-hosted platform | Upload of restricted networks is a blocker for agencies |
| Screen recording only | No scorecard, no reuse, no reproducibility |

## Success metrics and kill criteria
| Metric | Target | Kill if |
| :--- | :--- | :--- |
| Time from `.sumoviz` to clip | < 5 min | > 15 min median in user tests |
| First playback, 1-hour sample | < 10 s on a laptop | > 30 s |
| Users who run a second scenario | > 30% | < 10% after 3 months |
| Result shown with its limits (seeds, error) | 100% | any result shown without them |

## Risks
- Synthetic demand can look more precise than it is. Mitigation: every scorecard shows seed count and calibration error.
- Free data feeds change or disappear. Mitigation: feed URL and date are recorded in each bundle.
- Browser memory limits at city scale. Mitigation: windowing and subsampling tools, documented caps in [FORMAT](FORMAT.md).

## Next
Multi-seed confidence intervals, a held-out calibration corridor, and optional signal-priority modelling ([GTFS_TRANSIT_SYNC](GTFS_TRANSIT_SYNC.md), Level 2).
