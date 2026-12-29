# User Research & Evaluation Plan

**Status:** Hypotheses & test plan — **not yet validated with an external user panel.** Do not cite these targets as completed findings.

---

## 1. Purpose

Confirm that first-time users—across technical and non-technical roles—can open SUMO Lens, switch between cities and scenarios, interpret A/B results *without overclaiming*, and load their own SUMO output with minimal friction.

---

## 2. Personas & Jobs to Be Done

| Persona | Job to Be Done | Current Pain | Must-Have in SUMO Lens |
| :--- | :--- | :--- | :--- |
| **Traffic Researcher** | *"Turn my simulation into a credible visual for a conference or grant."* | Manual matplotlib/screen-cap workflows lose motion and context | Paired A/B, crisp 16:9 export, visible seed & error provenance |
| **Traffic Engineer** | *"Spot why the proposed signal plan performs worse at one junction."* | Reading raw `fcd.xml` and `stop-output.xml` is slow | Scrub/pause timeline, speed color ramp, clickable stops & lanes |
| **Policy Maker / Agency Staff** | *"Understand a corridor change quickly without installing tools."* | Cannot run SUMO; restricted networks cannot be uploaded | One link, instant city samples, plain-language KPIs |
| **Educator / Student** | *"Demonstrate queues, signals, and transit delay in class."* | Abstract diagrams hide real urban geometry | Zero-install browser playback, free open data |

---

## 3. Testable Hypotheses

| ID | Hypothesis | Test Method | Pass Threshold |
| :--- | :--- | :--- | :--- |
| **H1** | A new user can pick a city sample and start playback unaided | Unmoderated task (`n = 5`) | `≥ 4/5` succeed in `< 60 s` |
| **H2** | A user can correctly identify which arm (Baseline vs Intervention) improved transit reliability | Comprehension prompt after viewing scorecard (`n = 5`) | `≥ 4/5` correct |
| **H3** | A user recognizes a single-seed demo is **directional, not statistically significant** | Post-task question (`n = 5`) | `≥ 4/5` state caveat correctly |
| **H4** | A researcher can convert and load their own SUMO output using CLI or Colab | Moderated task (`n = 3`) | `≥ 2/3` finish in `< 10 min` |
| **H5** | Users distinguish trams from buses and read stop markers correctly, including under CVD | Simulated CVD check + `n = 3` users | `100%` shape/color identification |

---

## 4. Moderated Session Protocol (30 Minutes)

1. **Context (3 min):** Confirm role and current SUMO visualization workflow. Do not explain the UI beforehand.
2. **Task 1 — First playback (5 min):** *"Open the link, load New York or Zurich, and play the morning peak."* Record time, hesitations, and clicks.
3. **Task 2 — A/B interpretation (7 min):** *"Compare Baseline and Intervention. Which is better for trams, and how confident should we be?"* Listen for whether the user notices the single-seed note and delay sign (`-` = early).
4. **Task 3 — Map & view controls (5 min):** *"Switch between 2D/3D and themes, and inspect a transit stop."*
5. **Task 4 — Export or BYO data (7 min):** *"Export a short clip"* (policy/researcher) or *"Open the CLI/Colab tab and copy the command for your own run"* (engineer/researcher).
6. **Debrief (3 min):** Biggest point of confusion, what felt missing, and what they would show a stakeholder.

---

## 5. Known UX Risks to Verify

- **Sign conventions on transit delay:** Users may misread negative delay (`-14 s`) as "better" rather than "14 s early." Verify tooltip wording.
- **Technical terms:** `OTP`, `headway CV`, `bunching`, and `spatial holdout` need short plain-language hints.
- **Dense controls on narrow screens:** Ensure playback, city picker, and A/B toggle stay usable on 1280×720 laptops.
- **Basemap fallback clarity:** If the optional Maps Demo Key hits its daily cap, the fallback to open vector tiles / Blueprint 3D must feel intentional, not broken.
- **Visual overlap expectations:** Users may mistake interpolated long-tram turns for SUMO collisions. Confirm the `0 collision warning(s)` provenance is clear.

---

## 6. How Results Feed Back Into Product

- **Severity 1 (Blocker):** Misinterpreting A/B winner or failing to load a sample → fix before next demo release.
- **Severity 2 (Friction):** Needing >2 tries to find export, theme switch, or CLI tab → simplify label/placement.
- **Severity 3 (Polish):** Aesthetic preferences or advanced features → log for Level 2 backlog.
