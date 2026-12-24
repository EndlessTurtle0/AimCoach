# AI features in Aim Coach v2.1.0

Ids refer to `docs/ENHANCEMENT_ROADMAP.md`. "Model" means a trained scikit-learn model from `models/`.
No new model was trained for these features. Where a feature uses a model it falls back to rules without it.

## What each feature really is

| Id | Feature | Where | How it works | Uses a model |
|----|---------|-------|--------------|--------------|
| G1 | Skill radar | Insights > Overview | Four-axis chart of the rule-based skill ratings; dashed outline = ratings before your last 5 sessions | no |
| G4, G5 | Animation polish | Insights, menu | Radar grows in, overall count-up, slowly rotating rings behind the menu title | no |
| G7 | Coach orb and tip | Menu | Orb colour shows state (amber: no data, purple: plateau, green: ready); tips rotate every 9 s | no |
| G8 | Badges | Insights > Badges | 12 badges computed from session history, with progress bars | no |
| G11 | Crosshair presets and share code | Settings > Crosshair | 5 presets, and a text code (`AC1\|default\|cyan\|10\|4\|2\|1.0`) that is validated and clamped when pasted | no |
| G13 | Progress report | Insights > Export report | One self-contained HTML page (radar, forecast, weak spots, plan, sensitivity advice, last 10 sessions) in `data/reports/`; print it or save as PDF from a browser | no |
| A1 | Weak spots | Insights > Weak spots | From the last 8 shooting sessions: where misses land (left, right, high, low), hit rate on near, mid and far targets, low accuracy, lowest skill | no (statistics) |
| A2, A9 | Daily plan and warm-up | Insights > Overview | Warm-up with your strongest skill, then your two weakest; least-played drill of each skill; preset from the coach | uses the coach's preset (model if loaded) |
| A3 | Progress forecast | Insights > Overview | Straight-line trend of session ratings, projected 10 sessions ahead with a rough 80% band | no (regression) |
| A5 | What the skill model looks at | Insights > Weak spots | Top 6 features by model importance, and for your latest session whether each supports or goes against the model's tier (replace the stat with the typical value and see the confidence change) | yes |
| A6 | Stamina | Insights > Weak spots | Kills in the last third of a session compared with the first third, over 3 or more sessions of 30 s or longer | no |
| A8 | Plateau detector | Insights, orb | Slope and spread of the last 6 ratings: rising, plateau, declining | no |
| A12 | Tips | Menu orb, Insights | Template sentences chosen from the findings above | no |
| R1, R23 | Live skill and trend | Drill HUD | Rule-based rating from the partial session, with a rising or falling label comparing the last 10 s | no (heuristic) |
| R6, R33, R8 | Fatigue and tilt warnings | Drill HUD | Tilt: 3 misses within 1.8 s. Fatigue: kill rate under 65% of your session average after 30 s | no |
| R10 | Pace against your best run | Drill HUD | Score-over-time curve of your best earlier run of the same drill and preset | no |
| R11 | Final-score projection | Drill HUD | Current score rate times remaining time | no |
| R14 | Miss compass | Drill HUD | Average landing offset of your last 6 misses | no |
| R17 | Rhythm meter | Drill HUD | How even the time between kills is | no |
| R22, R45 | Focus score and focus ring | Drill HUD | 50% window accuracy, 25% rhythm, 25% pace against your own average; the ring around the crosshair changes colour | no (heuristic) |
| R44, R50 | HUD layouts and attention fade | Drill HUD, `F4` | Full panel, compact strip or off; the panel fades while your view moves faster than 260 deg/s | no |
| R7 | AI timeline | Results > AI timeline | One sample per second of focus, accuracy and score (against the best run), with markers and the best and toughest 10 s | no |

Also in this release: Sensitivity AI screen, typed DPI, sensitivity, FOV and FPS cap, Low/Medium/High effects, AI HUD setting.

## Notebook models used by the game (`models/ai_lab/`)

Train them with `AimCoach_AI_Training_v2.ipynb` in Colab, unzip the downloaded zip into `game/models/ai_lab/`
(NOT into `game/models/`: the notebook also writes a `tier_rf.joblib` with different inputs, which would break the game's own).
The game rebuilds every model input from its own session logs with the same code the notebook used
(`aim_coach/ai_models.py`). A missing or broken file only switches that feature back to its rules.

| Model file | Used for | Where |
|------------|----------|-------|
| `sens_advisor` | Estimates how far your setting is from your natural speed, then a damped, clipped step (60%, max 20%) | Sensitivity AI |
| `forecast_acc` | "Expected result" and a 90% band for each drill in today's plan | Insights > Overview |
| `style_clusters` + `style_scaler` | Aim style chip: Tracker, Fast flicker or Precise shooter (names come from the cluster centres) | Insights > Overview, report |

Not wired in yet: the notebook's `tier_rf`, `hit_prob`, `state_isolation_forest`, `focus_score.json` and `sens_calibrator.json`.
The notebook models were trained on simulated players, so treat their output as estimates.

## Not built (needs more time, or a newly trained model)

A4 style clustering, A10 sensitivity A/B test, A11 calibration wizard, A13 similar-drill recommender, G2 replay, G3 heatmap,
G13 as an in-app page, and real-time ideas R2, R3, R5, R9, R12, R13, R15, R16, R18, R19, R20, R21, R24 to R30, R32,
R34 to R43, R46 to R49. The live panel is deliberately heuristic: the trained models are not run during a drill.

## Honesty notes for the report

- `models/eval_report.txt` records that the shipped models were trained on simulated players.
- Focus score, live skill and projections are heuristics and are labelled as such on screen.
- The forecast is a straight-line trend and says so.
