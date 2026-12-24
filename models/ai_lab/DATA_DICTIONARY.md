# DATA DICTIONARY - Aim Coach AI Lab dataset (Colab build)

Tables are CSV. Every table has `source`: `sim` (train world), `sim_test` (held-out world) or `real`.
`truth_*` columns are latent simulator traits: validation only, NEVER model inputs.

- sessions: one row per session (footer summary, mouse setup, label = self-reported level, truth_ability, truth_*_cm360)
- players: one row per player (history summary + truth_* traits)
- shots: one row per target (position, size, distance_m = z, reason, reaction_ms, hit, error-flip counts)
- windows: rolling 1/2/5 s windows. `label_next_10s_accuracy` is FUTURE information (leakage): never a feature
- mouse_summary: per-target path length, speed, velocity peaks, smoothness = straightness (chord / path length, 0..1)
- sens_experiments: players who played one drill+preset at 3+ sensitivities; truth_optimal_cm360 = simulator's natural cm/360
- sequences: ordered per-player session history

Everything here comes from SIMULATED players. Never describe it as real-player results.
