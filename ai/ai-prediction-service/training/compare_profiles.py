#!/usr/bin/env python3
"""Decide, by a rule fixed BEFORE looking, whether `release_plus` should replace `release_only` for serving.

Reads reports/v2*/metrics_v2.json written by train_v2.py. The decision uses VALIDATION only:
  adopt release_plus  <=>  validation log-loss improves by at least MIN_LOGLOSS_GAIN
                           AND validation macro-F1 does not drop by more than MAX_F1_DROP.
The diagnostic holdout is printed for information; it is never used to choose (it was inspected before).
Whatever is chosen, re-confirm on the clean window after 2027-11-27 (training/freeze_v2.py + evaluate_frozen.py).

Usage: python3 training/compare_profiles.py [--ecosystem npm|maven] [--metrics path]
"""
import argparse, json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MIN_LOGLOSS_GAIN = 0.003
MAX_F1_DROP = 0.005
BASE, NEW = "release_stop_release_only", "release_stop_release_plus"


def decide(runs: dict) -> dict:
    if BASE not in runs or NEW not in runs:
        return {"decision": "undecided", "reason": "both profiles must be present in metrics_v2.json (rebuild the dataset, retrain)"}
    v = {t: runs[t]["validation"]["models"]["model"] for t in (BASE, NEW)}
    h = {t: runs[t]["diagnostic_holdout"]["models"]["model"] for t in (BASE, NEW)}
    gain = v[BASE]["log_loss"] - v[NEW]["log_loss"]
    f1_delta = v[NEW]["macro_f1"] - v[BASE]["macro_f1"]
    adopt = gain >= MIN_LOGLOSS_GAIN and f1_delta >= -MAX_F1_DROP
    return {"decision": "adopt release_plus (set V2_SERVING_PROFILE=release_plus)" if adopt else "keep release_only",
            "rule": f"validation log-loss gain >= {MIN_LOGLOSS_GAIN} and macro-F1 drop <= {MAX_F1_DROP}",
            "validation": {"log_loss_gain": round(gain, 4), "macro_f1_delta": round(f1_delta, 4),
                           "release_only": {k: round(v[BASE][k], 4) for k in ("log_loss", "macro_f1")},
                           "release_plus": {k: round(v[NEW][k], 4) for k in ("log_loss", "macro_f1")}},
            "diagnostic_holdout_for_information_only": {
                "log_loss_gain": round(h[BASE]["log_loss"] - h[NEW]["log_loss"], 4),
                "macro_f1_delta": round(h[NEW]["macro_f1"] - h[BASE]["macro_f1"], 4)}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ecosystem", choices=["npm", "maven"], default="npm")
    ap.add_argument("--metrics", type=Path)
    a = ap.parse_args()
    path = a.metrics or ROOT / "reports" / ("v2" if a.ecosystem == "npm" else "v2_maven") / "metrics_v2.json"
    print(json.dumps(decide(json.loads(path.read_text(encoding="utf-8"))["runs"]), indent=2))


if __name__ == "__main__":
    main()
