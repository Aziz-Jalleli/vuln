#!/usr/bin/env python3
"""Freeze the v2 serving candidate and pre-register how it will be judged on the first clean window.

Writes models/v2/FROZEN.json: SHA-256 of the model, metadata, dataset info and the code that defines features,
labels, training and the build; the decision threshold; and the evaluation protocol. After freezing, do NOT
retrain, re-threshold or re-calibrate this model before running training/evaluate_frozen.py.

Usage: python3 training/freeze_v2.py [--ecosystem npm|maven] [--profile release_only|release_plus] [--models-dir models/v2] [--data-dir data/v2] [--force]
(Maven defaults: models/v2_maven, data/v2_maven.)
"""
import argparse, hashlib, json
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CODE = ["app/features.py", "app/calibration.py", "app/confidence.py", "training/build_dataset_v2.py", "training/train_v2.py",
        "training/evaluate_frozen.py"]


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ecosystem", choices=["npm", "maven"], default="npm")
    ap.add_argument("--models-dir", type=Path)
    ap.add_argument("--data-dir", type=Path)
    ap.add_argument("--profile", choices=["release_only", "release_plus"], default="release_only")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    TAG = f"release_stop_{a.profile}"
    suffix = "v2" if a.ecosystem == "npm" else "v2_maven"
    a.models_dir = a.models_dir or ROOT / "models" / suffix
    a.data_dir = a.data_dir or ROOT / "data" / suffix
    out = a.models_dir / "FROZEN.json"
    if out.exists() and not a.force:
        raise SystemExit(f"{out} already exists: the model is already frozen (use --force only to re-freeze deliberately).")
    meta = json.loads((a.models_dir / f"metadata_{TAG}.json").read_text(encoding="utf-8"))
    if meta.get("ecosystem", "npm") != a.ecosystem:
        raise SystemExit(f"REFUSED: {a.models_dir} holds a {meta.get('ecosystem', 'npm')} model, not {a.ecosystem}.")
    info = json.loads((a.data_dir / "dataset_info_v2.json").read_text(encoding="utf-8"))
    collected = datetime.fromisoformat(info["collected_at"]).replace(tzinfo=timezone.utc)
    frozen = {
        "frozen_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "ecosystem": a.ecosystem, "model_tag": TAG, "model_version": meta["model_version"],
        "label_policy_version": meta["label_policy_version"],
        "decision_threshold": meta["decision_threshold"], "calibration": meta.get("calibration"),
        "sha256": {"model": sha(a.models_dir / f"maintenance_{TAG}.json"),
                   "metadata": sha(a.models_dir / f"metadata_{TAG}.json"),
                   "dataset_info": sha(a.data_dir / "dataset_info_v2.json"),
                   "code": {c: sha(ROOT / c) for c in CODE if (ROOT / c).exists()}},
        "first_clean_window": {
            "T": collected.date().isoformat(),
            "outcomes_complete_on": (collected + timedelta(days=365)).date().isoformat(),
            "how_to_build": "After re-collecting data with collected_at >= outcomes_complete_on, run build_dataset_v2.py: its "
                            "'test' period has T = collected_at - 365d and must equal this T."},
        "protocol": {
            "primary_metric": "macro-F1 on packages active at T (>=1 release in prior 12 months)",
            "primary_criterion": "lower bound of the 95% repository-cluster bootstrap CI of (model - simple rule) macro-F1 on "
                                 "active_at_T is > 0, using the frozen threshold",
            "simple_rule": "predict stop when days_since_last_stable_release >= 365 (missing counts as stop)",
            "also_report": ["all rows", "inactive_at_T", "prerelease-heavy active (>=0.9)", "ECE and 10-bin calibration table (raw)",
                            "Brier", "PR-AUC", "per-class precision/recall/F1"],
            "forbidden_before_reporting": ["retraining", "changing the threshold", "changing the calibrator",
                                           "changing the label policy or features"],
        },
    }
    out.write_text(json.dumps(frozen, indent=2) + "\n", encoding="utf-8")
    print(f"frozen {meta['model_version']} -> {out}\nfirst clean window: T={frozen['first_clean_window']['T']}, "
          f"outcomes complete on {frozen['first_clean_window']['outcomes_complete_on']}")


if __name__ == "__main__":
    main()
