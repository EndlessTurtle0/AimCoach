# Aim Coach: Enhancement Roadmap (concepts only, nothing built yet)

Put this file in `game/docs/` next to the other project documents. Idea numbers are kept from the first version, so removed ideas leave gaps (G6, G9, G10, G12, A7 and all of section 4 are removed).

**How to read the "AI type" column.** *Real ML* means a trained model is involved. *Analysis* means statistics or rules on the player's own data. *Design* means no AI, only interface. Use these words in the report so the claims stay honest.

> Note for the report: `models/eval_report.txt` says the models were trained on simulated players. Word live features as "model estimate", not "learned from real players", unless the models are retrained on collected data first.

---

## 1. GUI enhancements

| # | Idea | What the player sees | AI type | Effort |
|---|------|----------------------|---------|--------|
| G1 | **Skill radar chart** | Four-axis spider chart on the dashboard with a faint "last week" outline behind it | Design | Low |
| G2 | **Post-drill replay** | Crosshair path drawn as a glowing trail, with hit and miss markers and a scrubber (logs hold about 100 Hz mouse data) | Design | Medium |
| G3 | **Hit heatmap** | Glowing overlay on the target wall showing where you hit and miss | Analysis | Medium |
| G4 | **Animated polish** | Count-up numbers, screen transitions, level-up particle burst, streak flame | Design | Low |
| G5 | **Living background** | Slowly rotating 3D target or parallax grid behind the menu | Design | Low |
| G7 | **Coach orb** | Small orb in the corner whose colour shows the AI state (scanning, confident, calibrating) and shows short tips | Design | Low |
| G8 | **Achievements and badges** | Badge wall: first 90% accuracy, 7-day streak, all four skills played | Design | Low |
| G11 | **Crosshair presets** | One-click presets (dot, small cross, gap cross) plus a copy/paste crosshair code | Design | Low |
| G13 | **Progress report page** | One-click printable summary (ratings, trend, sensitivity advice) for the project demo | Analysis | Medium |

## 2. More AI features

| # | Idea | What it does | AI type | Effort |
|---|------|--------------|---------|--------|
| A1 | **Weakness finder** | Finds miss patterns, for example "you miss low-left far targets", and suggests a drill | Analysis | Medium |
| A2 | **Daily training plan** | Uses the improvement model to forecast which drills give the biggest predicted gain, then builds a 10-minute plan | Real ML (existing model) | Medium |
| A3 | **Progress forecast** | Rating trend projected two weeks ahead with a confidence band | Analysis (regression) | Low |
| A4 | **Aim style profile** | Clusters players into flicker, tracker or balanced | Real ML (unsupervised) | Medium |
| A5 | **"Why did the AI say that?"** | Feature-importance bars showing which stats pushed you toward your tier | Real ML (explainability) | Medium |
| A6 | **Fatigue and consistency detector** | Performance drop inside a session, best time of day | Analysis or Isolation Forest | Medium |
| A8 | **Plateau detector** | Notices when progress has stalled for N sessions and suggests a change of drill or difficulty | Analysis | Low |
| A9 | **Smart warm-up** | AI-chosen 3-drill warm-up based on your weakest skill | Real ML (existing model) | Low |
| A10 | **Sensitivity A/B test** | AI picks two sensitivities, you play both, and the app reports whether the difference is statistically meaningful | Analysis (stats test) | Medium |
| A11 | **Sensitivity calibration wizard** | Short guided test at several sensitivities that feeds the Sensitivity AI with better evidence | Analysis | Medium |
| A12 | **Natural-language tips** | Short written coaching tips generated from the player's metrics with templates | Analysis | Low |
| A13 | **Similar drill recommender** | "Players who improved on Wide Flick also trained Blink Shot" | Real ML (similarity) | Medium |

## 3. Real-time AI during drills

### 3a. Ideas from the first version

| # | Idea | What the player sees | AI type | Effort |
|---|------|----------------------|---------|--------|
| R1 | **Live skill gauge** | Small gauge that re-runs the tier model every 1 to 2 seconds on a rolling window | Real ML | Medium |
| R2 | **Predicted vs actual line** | Mini graph of the model's expected accuracy against your running accuracy | Real ML | Medium |
| R3 | **Overshoot meter** | Bar that fills when you cross past a target and correct | Analysis | Low |
| R4 | **Reaction-time sparkline** | Rolling median reaction time so a dip in focus is visible | Analysis | Low |
| R5 | **Adaptive difficulty** | AI nudges target size or speed to keep you near a target hit rate, with a note such as "AI: speed +8%" | Analysis or model | High |
| R6 | **Live fatigue warning** | Subtle banner when your last 20 s are well below your session average | Analysis | Low |
| R7 | **AI timeline on results** | All live curves saved and replayed on the results screen with markers for key moments | Real ML + Design | Medium |
| R8 | **Live coach whisper** | One short line during a drill, for example "slow down on small targets" | Analysis | Low |

### 3b. New ideas

| # | Idea | What the player sees | AI type | Effort |
|---|------|----------------------|---------|--------|
| R9 | **Race the AI ghost** | A bot at your predicted tier plays the same drill in the background and a thin line shows its score against yours (the project already has a simulated player, `bot.py`) | Real ML (tier model sets the bot level) | Medium |
| R10 | **Personal-best pace ghost** | A faint line of your best run's score over time, so you see live whether you are ahead or behind | Analysis | Low |
| R11 | **Live final-score projection** | "On pace for 11,800" that updates as you play, with a narrowing confidence band | Analysis (regression) | Low |
| R12 | **Tier probability bars** | Four small bars (beginner to experienced) that shift live from the model's class probabilities | Real ML (`predict_proba`) | Medium |
| R13 | **Hit-probability meter** | Estimates how likely your next shot is to hit, from target size, distance and your recent form | Real ML or logistic regression | Medium |
| R14 | **Miss compass** | Small compass showing the direction of your recent misses, for example "drifting low-left" | Analysis | Low |
| R15 | **Fitts' law live scatter** | Each hit is a dot of target distance against reaction time, with a fitted line; a flat line means consistent speed | Analysis (regression) | Medium |
| R16 | **Aim smoothness score** | Scores how straight and steady your crosshair path was in the last second | Analysis | Medium |
| R17 | **Rhythm meter** | Shows how even your time between hits is, so a steady rhythm lights up green | Analysis | Low |
| R18 | **Anomaly flash** | A brief marker on shots far off your own baseline, for example a very slow hit | Analysis or Isolation Forest | Medium |
| R19 | **Weak-zone spawning** | The drill spawns more targets in the screen areas where you miss most, with a note "AI: training low-left" | Analysis | High |
| R20 | **Live sensitivity signal** | A small "sens fit" light fed by the running overshoot rate: green when well tuned, amber when you cross past targets too often | Analysis (links to Sensitivity AI) | Low |
| R21 | **Audio feedback** | Pitch or tick sound that rises when you beat your pace ghost and softens when you fall behind | Design + Analysis | Low |
| R22 | **Focus score** | One live number from 0 to 100 combining speed, accuracy and smoothness | Analysis | Low |

### 3c. 28 more ideas

| # | Idea | What the player sees | AI type | Effort |
|---|------|----------------------|---------|--------|
| R23 | **Tier trajectory arrow** | Arrow beside the live gauge showing whether the model's tier estimate is rising, flat or falling during this drill | Real ML | Low |
| R24 | **Live next-session forecast** | "If you keep this form, next session is about 74% accuracy", refreshed every few seconds from the improvement model | Real ML | Medium |
| R25 | **Preset fit advisor** | Live hint that the current difficulty is too easy or too hard ("P4 suggested next") | Real ML or rules | Low |
| R26 | **Confidence ring** | Ring around the live gauge whose thickness shows how much data the estimate rests on | Real ML + Design | Low |
| R27 | **Pause what-if** | Pause screen shows the model's estimate if your sensitivity were 10% lower or higher | Real ML | Medium |
| R28 | **Own-path ghost crosshair** | A faint ghost crosshair replays the path of your own best run, so you chase yourself | Analysis + Design | Medium |
| R29 | **Auto-matched bot ghost** | The ghost bot from R9 speeds up or slows down live to stay neck and neck with you | Real ML | High |
| R30 | **Speed-accuracy dial** | A live dot on a speed against accuracy plane with your own historical curve, showing if you can afford to push speed | Analysis | Medium |
| R31 | **Warm-up detector** | Shows "warming up" until your performance settles, then "in the zone" | Analysis (change point) | Low |
| R32 | **Hot-streak and slump chart** | Small CUSUM line that rises on sustained improvement and falls on a slump | Analysis | Medium |
| R33 | **Tilt detector** | After several fast misses in a row, a gentle "slow down and reset" prompt | Analysis | Low |
| R34 | **Find vs confirm split bar** | Bar splitting your time per target into finding the target and confirming the shot | Analysis | Low |
| R35 | **Correction counter** | Live count of tiny corrections per target (fewer is better) | Analysis | Low |
| R36 | **Overshoot vs undershoot bar** | Two-sided bar showing whether you tend to fly past or stop short, linked to the Sensitivity AI | Analysis | Low |
| R37 | **Distance-band accuracy** | Three bars: hit rate on near, mid and far targets | Analysis | Low |
| R38 | **Polar hit-rate dial** | Eight-sector ring showing hit rate by direction from the crosshair, filling in live | Analysis | Medium |
| R39 | **Goal tracker** | Pick a goal such as 90% accuracy and see what you still need, for example "6 of the next 8" | Analysis | Low |
| R40 | **Milestone toasts** | Brief pop-ups such as "best 10-hit streak this week" | Analysis | Low |
| R41 | **Dynamic target mix** | The drill shows more of the target sizes or types you are slowest on, with a note "AI: more small targets" | Analysis | High |
| R42 | **Habit breaker** | If you always overshoot to one side, the AI spawns more targets on that side to retrain the habit | Analysis | High |
| R43 | **Pause-screen AI recap** | Pausing shows a mini report so far: live tier estimate, best streak, weakest moment | Real ML + Analysis | Low |
| R44 | **HUD layouts** | F4 cycles strip, full panel and minimal dots so the player picks how much AI to see | Design | Low |
| R45 | **Focus ring on the crosshair** | A thin ring around the crosshair that shifts colour with the live focus score, readable without looking away | Design + Analysis | Low |
| R46 | **Screen-edge glow** | Subtle green or amber edge tint showing whether you are ahead or behind your pace ghost | Design | Low |
| R47 | **Best and worst shot slow-mo** | After the drill the AI picks your best and worst shot and replays them in slow motion | Analysis + Design | Medium |
| R48 | **Difficulty-adjusted accuracy** | Each target gets a difficulty value (distance, size, direction change) and the HUD shows hit rate adjusted for it, a fairer skill measure | Analysis | Medium |
| R49 | **Live "why" panel** | Holding a key shows the top three features pushing the live tier estimate | Real ML (explainability) | Medium |
| R50 | **Attention-aware HUD** | HUD panels fade during fast flick sequences and return in calm moments, so the AI never distracts | Design + Analysis | Medium |

**Rules for the live HUD**

- Keep it small and toggleable with a key (for example F4), with a compact and a full layout.
- Run models once every 1 to 2 seconds, never per frame, so scikit-learn does not hurt the frame rate.
- Cheap analysis (R3, R10, R14, R17) can update every frame. Model-based items (R1, R2, R9, R12, R13) should use a timer.
- Log the AI HUD values into the session log only if the log schema version is bumped and the validator is updated.

---

## Suggested order

1. **Quick wins that look good in a demo:** G1 radar chart, G4 animations, G7 coach orb, G8 badges.
2. **Strong AI story for the report:** A5 explainer, A2 daily plan, A1 weakness finder.
3. **Real-time showpiece (best first set):** R10 pace ghost, R12 tier probability bars, R2 predicted vs actual line, R3 overshoot meter, R44 HUD layouts, then R7 AI timeline on results.
4. **If time remains:** R9 race the AI ghost, R49 live "why" panel, R48 difficulty-adjusted accuracy, R15 Fitts' law scatter, G2 replay with G3 heatmap, A10 sensitivity A/B test, R5 adaptive difficulty.

Effort key: Low about half a day, Medium about one to two days, High more than two days.
