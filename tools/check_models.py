"""Build helper: try to load every model with the scikit-learn installed in this environment.

    python tools/check_models.py            -> exit 0 if all load, 1 if the GAME models fail, 2 if only ai_lab fails

Used by BUILD_EXE.bat before PyInstaller runs, so a version mismatch is caught (and fixed) before packaging.
"""
import os
import sys
import warnings

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import joblib  # noqa: E402
import sklearn  # noqa: E402

print(f"scikit-learn {sklearn.__version__}, joblib {joblib.__version__}")
game_ok, lab_ok = True, True
for folder, names in (("models", ("tier_rf", "improve_acc", "improve_rt")),
                      (os.path.join("models", "ai_lab"), ("sens_advisor", "forecast_acc", "style_clusters", "style_scaler"))):
    for n in names:
        p = os.path.join(ROOT, folder, n + ".joblib")
        if not os.path.exists(p):
            print(f"  missing  {folder}\\{n}.joblib")
            continue
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                joblib.load(p)
            print(f"  OK       {folder}\\{n}.joblib")
        except Exception as e:
            print(f"  FAILED   {folder}\\{n}.joblib  ({type(e).__name__}: {str(e)[:100]})")
            if folder == "models":
                game_ok = False
            else:
                lab_ok = False
sys.exit(0 if game_ok and lab_ok else (1 if not game_ok else 2))
