# Aim Coach log format, version 1.1.0

One file per session, in `data/logs/`, named `session_<player8>_<YYYYMMDD_HHMMSS>_<session8>.jsonl`.
JSONL = one JSON object per line. Lines are flushed regularly, so a crash leaves a usable file.
Check any file with `python validate_log.py <file>`.

**Time:** `t` is the DRILL clock in milliseconds. It starts at 0 when the countdown ends and stops while paused.
**Angles:** degrees. x = right, y = up, z = forward. Yaw is positive to the right, pitch is positive upward.
**Signed errors** are target minus crosshair: `yaw_err_deg > 0` means the target is to the right of the crosshair,
`pitch_err_deg > 0` means above it. `angular_error_deg` is the unsigned angle between the view direction and the
direction to the target centre (0 to 180).

## Rules

- Readers ignore unknown event types and unknown fields. New versions only add fields and never rename them.
- A file with no `session_end` line is valid but incomplete (crash or abandoned drill). Skip it for modelling.
- No names, emails or machine identifiers ever appear. Players are identified by a random `player_id` (uuid4).
- The sample rate and field meanings are frozen for version 1.x.

## Line 1: `session_meta`

| Field | Meaning |
|---|---|
| `type`, `log_version`, `t` | `"session_meta"`, `"1.1.0"`, 0.0 |
| `player_id`, `session_id` | random uuid4 values |
| `date_utc` | start time, ISO 8601 |
| `self_reported_level` | `beginner`, `intermediate` or `experienced` (rough label) |
| `dpi`, `sensitivity`, `fov_h` | mouse DPI, in-game sensitivity, horizontal field of view in degrees |
| `edpi`, `cm_360` | DPI x sensitivity, and cm of mouse travel for a full turn (360 / (dpi x sens x 0.022) x 2.54) |
| `drill_id`, `skill_tag`, `preset_id` | which drill, `accuracy`/`reaction`/`tracking`/`strafing`, and `P1`..`P5` |
| `weapon_id` | `"hitscan"` |
| `drill_definition` | the full drill as played, after the preset was applied |
| `rng_seed` | the random seed of this session. With the same seed and the same drill the spawn sequence is identical |
| `app_version` | game version |

## Events

| `type` | Key fields |
|---|---|
| `target_spawn` | `target_id`, `x`, `y`, `z`, `size_m`, `maneuver`, `speed_mps`, `lifetime_s`, `correct` (false = decoy or not yet next), `seq` (Sequence Shot number) |
| `target_despawn` | `target_id`, `reason` (`killed`, `timeout`, `cleared`, `ended`), `reaction_ms` when killed |
| `shot` | `hit`, `target_id` (when hit), `hit_decoy`, `nearest_target_id`, `angular_error_deg`, `yaw_err_deg`, `pitch_err_deg`, `distance_m`, `view_yaw_deg`, `view_pitch_deg`, `score_delta`, `score_total`, `streak`, `multiplier` (combo, score only) |
| `aim_sample` | exactly every 10 ms (100 Hz) of drill time in every drill: `yaw_deg`, `pitch_deg`. While a target is alive also `target_id`, `target_yaw_deg`, `target_pitch_deg`, `yaw_err_deg`, `pitch_err_deg`, `angular_error_deg`, `distance_m` |
| `session_paused` | pause started (drill clock stops) |
| `session_resumed` | `wall_delta_ms`: real time spent paused |

For a miss, the error fields refer to the nearest alive target (so overshoot and undershoot are visible).
Tracking drills do not fire shots; their data is in `aim_sample`.

## Last line: `session_end`

`shots`, `hits`, `misses`, `kills`, `timeouts`, `accuracy`, `score`, `kills_per_second`, `mean_reaction_ms`,
`tracking_time_on_target_pct`, `mean_angular_error_deg` (from aim samples), `mean_shot_error_deg` (from shots),
`duration_s`, `wall_duration_s`, `pause_total_s`, `best_streak`, and frame-time quality fields `avg_fps`, `p99_frame_ms`, `max_frame_ms`.
Low frame rates make aim data noisy, so Phase 2 can drop sessions with a high `p99_frame_ms`.

## Version history

- 1.1.0: added `rng_seed`, `seq`, `streak`, `multiplier`, `best_streak` and the frame-time fields. Nothing renamed or removed.
- 1.0.0: first release.
