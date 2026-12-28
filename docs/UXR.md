# User Research Plan

Status: hypotheses and test plan. Not yet validated with a panel; do not cite as findings.

## Personas and jobs to be done
| Persona | Job | Frustration today | Must-have |
| :--- | :--- | :--- | :--- |
| Researcher | "Show my result so reviewers believe it" | Screenshots lose motion and context | Paired A/B, exportable clip, stated limits |
| Traffic engineer | "Find why the new plan is worse here" | Reading FCD files by hand | Scrub, pause, per-lane speed, signal state |
| Agency analyst | "Brief leadership without a graphics team" | Restricted data cannot be uploaded | Local-only, one link |
| Educator | "Make signals and transit intuitive" | Abstract diagrams | Free, instant samples |

## Key hypotheses
| ID | Hypothesis | Test | Pass |
| :--- | :--- | :--- | :--- |
| H1 | A first-time user can load a city sample and start playback unaided | 5 users, unmoderated task | ≥ 4 of 5 in < 60 s |
| H2 | Users can name which scenario is better after viewing the scorecard | 5 users, comprehension question | ≥ 4 of 5 correct |
| H3 | Users understand a result is single-seed and directional | Post-task question | ≥ 4 of 5 |
| H4 | A researcher can bring their own SUMO run in under 10 minutes using Colab or the CLI | 3 researchers, moderated | ≥ 2 of 3 |
| H5 | Tram and bus are told apart, including with color-vision deficiency | Simulated-CVD check + 3 users | 100% correct |

## Method
Task-based sessions (30 min). Think-aloud. Record time to first playback, errors, and quotes. Run once per release that changes the load dialog, scorecard, or legend.

## Known risks to watch
- Dense text in dialogs (we cut labels once; re-test).
- Terms such as "OTP", "bunching", "holdout" need plain-language tooltips.
- Map provider limits (demo key daily cap) must fail gracefully.
