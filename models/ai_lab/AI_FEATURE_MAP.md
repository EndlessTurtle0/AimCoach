# AI Feature Map

All models were trained on SIMULATED players. Word live features as 'model estimate', never as 'learned from real players'.

| model | roadmap IDs | inputs | output | metrics | latency_ms | live_safe |
|---|---|---|---|---|---|---|
| focus_score | R22,R30,R45,R46,R47 | 4 | focus 0-100 from the last 10 s of play (formula, no model file) | {"corr_next_acc_plain": 0.8562, "corr_next_acc_heuristic": 0.8318, "corr_next_acc_fitted": 0.8673, "corr_heldout_fitted": 0.8632} | n/a (formula) | n/a |
| forecast_acc | A2,A3,A9,R25 | 17 | next_accuracy | {"model_mae": 0.1161, "persistence_mae": 0.1948, "mean_so_far_mae": 0.1703, "band_90": 0.2617, "band_coverage_heldout_players": 0.8962} | 11.89 | no (use a timer) |
| hit_prob | R13,R48,R15,R37,R38,R14 | 23 | p_first_shot_hit | {"roc_auc": 0.8944, "geometry_only_auc": 0.6524, "brier_cv": 0.1124, "brier_constant": 0.1892, "calibration_error": 0.0037, "heldout_world_auc": 0.9001} | 4.03 | yes |
| sens_advisor | A10,A11,R20,R27,R36 | 17 | gap = log(natural cm360 / current cm360); positive = go slower (lower sensitivity) | {"mae": 0.1296, "keep_mae": 0.3731, "rule_mae": 0.3651, "median_gap_before": 0.3195, "median_gap_after_step": 0.1965, "share_improved": 0.8526, "share_harmed": 0.1091, "experiment_median_abs_log_err": 0.3061, "experiment_within_2x": 0.7963} | 3.35 | yes |
| sens_calibrator | A10,A11 | 3 | recommended cm/360 (formula, no model file) | {"median_err_current": 0.2827, "median_err_method": 0.1388, "heldout_err_current": 0.2723, "heldout_err_method": 0.1314} | n/a (formula) | n/a |
| state_isolation_forest | A6,A8,R6,R18,R31,R32,R33 | 3 | anomaly flag | {"contamination": 0.1, "next10s_acc_anomalous": 0.6081, "next10s_acc_normal": 0.6936} | 10.67 | no (use a timer) |
| style_clusters | A1,A4,A12,A13 | 4 | cluster id | {"silhouette": 0.3872} | 0.30 | yes |
| style_scaler | A1,A4,A12,A13 | 4 | standardized features | {} | 0.17 | yes |
| tier_rf | R1,R12,R23,R26,R49,A5 | 25 | tier probability + label | {"session_acc": 0.8978, "player_acc": 0.9817, "majority_baseline": 0.3725, "heldout_world_acc": 0.8908} | 35.21 | no (use a timer) |

- live_safe = one inference under 10 ms (run once per 1-2 s during a drill, never per frame).
- truth_* columns are validation-only, never model inputs.

## Claims we can make (computed from this run)
- **tier_rf**: session tier accuracy = 0.8978 vs majority class 0.3725
- **tier_rf**: tier accuracy on the held-out world = 0.8908 vs majority class 0.3625
- **forecast_acc**: next-session accuracy MAE = 0.1161 vs best of persistence / mean-so-far 0.1703
- **forecast_acc**: forecast MAE on the held-out world = 0.1160 vs best baseline 0.1707
- **sens_advisor**: gap MAE (model vs keep-as-is) = 0.1296 vs predict no change 0.3731
- **sens_advisor**: gap MAE (model vs the game's overshoot rule) = 0.1296 vs overshoot rule 0.3651
- **sens_advisor**: median |gap| after one damped step = 0.1965 vs before the step 0.3195
- **sens_advisor**: held-world median |gap| after one step = 0.1776 vs before the step 0.2961
- **sens_calibration**: wizard (acc_x_kps/best) vs keeping the current setting = 0.1388 vs keep current 0.2827
- **sens_calibration**: same method on the held-out world = 0.1314 vs keep current 0.2723
- **hit_prob**: ROC-AUC vs geometry-only model = 0.8944 vs size/distance/speed only 0.6524
- **hit_prob**: Brier score vs constant = 0.1124 vs constant rate 0.1892
- **hit_prob**: calibration error (lower is better) = 0.0037 vs 0.05 limit 0.0500
- **hit_prob**: held-world ROC-AUC = 0.9001 vs chance 0.5000
- **state_isolation_forest**: next-10s accuracy after an anomalous window = 0.6081 vs normal windows 0.6936
- **style_clusters**: silhouette score = 0.3872 vs 0.25 rule of thumb 0.2500
- **focus_score**: fitted weights vs plain window accuracy = 0.8673 vs plain accuracy 0.8562
- **focus_score**: fitted weights on the held-out world = 0.8632 vs plain accuracy 0.8495

## Claims we cannot make
- **focus_score**: game heuristic vs plain window accuracy = 0.8318 vs plain accuracy 0.8562 (not better by the required margin)
- Any result here describes real players. Retrain on collected real logs first.