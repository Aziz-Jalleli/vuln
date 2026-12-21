#!/usr/bin/env python3
"""Training-only class-margin calibration experiment; does not alter the model."""
import json
from pathlib import Path

import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.metrics import confusion_matrix, f1_score, precision_recall_fscore_support
from sklearn.model_selection import StratifiedGroupKFold

ROOT = Path(__file__).resolve().parent.parent
LABELS = ["low", "medium", "high"]
LABEL_TO_ID = {label: i for i, label in enumerate(LABELS)}


def score(y, pred):
    p, r, f, support = precision_recall_fscore_support(y, pred, labels=range(3), zero_division=0)
    return {
        "macro_f1": float(f1_score(y, pred, labels=range(3), average="macro", zero_division=0)),
        "accuracy": float(np.mean(y == pred)),
        "per_class_f1": {label: float(f[i]) for i, label in enumerate(LABELS)},
        "per_class_support": {label: int(support[i]) for i, label in enumerate(LABELS)},
        "confusion_matrix_actual_rows_predicted_columns_low_medium_high":
            confusion_matrix(y, pred, labels=range(3)).tolist(),
    }


def with_bias(probabilities, bias):
    logits = np.log(np.clip(probabilities, 1e-12, 1.0)) + np.asarray(bias, dtype=float)
    return logits.argmax(axis=1)


def choose_bias(y, probabilities):
    logp = np.log(np.clip(probabilities, 1e-12, 1.0))
    grid = np.round(np.arange(-0.8, 0.8001, 0.05), 2)
    best = (float("-inf"), (0.0, 0.0))
    for low_bias in grid:
        for medium_bias in grid:
            pred = (logp + np.array([low_bias, medium_bias, 0.0])).argmax(axis=1)
            value = f1_score(y, pred, labels=range(3), average="macro", zero_division=0)
            if value > best[0]:
                best = (float(value), (float(low_bias), float(medium_bias)))
    return list(best[1]), best[0]


def paired_bootstrap(y, before, after, n=2000, seed=42):
    rng = np.random.default_rng(seed)
    diff = []
    for _ in range(n):
        ix = rng.integers(0, len(y), len(y))
        diff.append(
            f1_score(y[ix], after[ix], labels=range(3), average="macro", zero_division=0)
            - f1_score(y[ix], before[ix], labels=range(3), average="macro", zero_division=0)
        )
    return [float(np.percentile(diff, 2.5)), float(np.percentile(diff, 97.5))]


def main():
    options = {"keep_default_na": False, "na_values": [""]}
    oof = pd.read_csv(ROOT / "reports" / "training_oof_predictions.csv", **options)
    y = oof["label"].map(LABEL_TO_ID).to_numpy()
    probabilities = oof[[f"probability_{label}" for label in LABELS]].to_numpy(dtype=float)
    groups = oof["package"].to_numpy()
    splitter = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=2026)
    fit_idx, validation_idx = next(splitter.split(probabilities, y, groups=groups))
    bias, fit_macro = choose_bias(y[fit_idx], probabilities[fit_idx])
    train_baseline = probabilities[fit_idx].argmax(axis=1)
    valid_baseline = probabilities[validation_idx].argmax(axis=1)
    valid_adjusted = with_bias(probabilities[validation_idx], [*bias, 0.0])

    dataset_info = json.loads((ROOT / "data" / "dataset_info.json").read_text(encoding="utf-8"))
    metadata = json.loads((ROOT / "models" / "metadata.json").read_text(encoding="utf-8"))
    test = pd.read_csv(ROOT / "data" / "dataset_test.csv", **options)
    y_test = test["label"].map(LABEL_TO_ID).to_numpy()
    model = xgb.Booster()
    model.load_model(str(ROOT / "models" / "maintenance_risk.json"))
    dm = xgb.DMatrix(test[metadata["features"]], feature_names=metadata["features"])
    test_probabilities = model.predict(dm)
    test_baseline = test_probabilities.argmax(axis=1)
    test_adjusted = with_bias(test_probabilities, [*bias, 0.0])

    result = {
        "method": "Choose additive low/medium log-probability margins on 4 grouped OOF folds; validate on the fifth; apply once to held-out test.",
        "model_version": metadata["model_version"],
        "train_rows": int(len(oof)),
        "calibration_fit_rows": int(len(fit_idx)),
        "calibration_validation_rows": int(len(validation_idx)),
        "same_package_kept_in_one_calibration_partition": True,
        "selected_biases": {"low": bias[0], "medium": bias[1], "high": 0.0},
        "calibration_fit": {
            "uncalibrated": score(y[fit_idx], train_baseline),
            "calibrated_macro_f1_optimization_score": fit_macro,
        },
        "calibration_validation": {
            "uncalibrated": score(y[validation_idx], valid_baseline),
            "calibrated": score(y[validation_idx], valid_adjusted),
        },
        "held_out_test_once": {
            "uncalibrated": score(y_test, test_baseline),
            "calibrated": score(y_test, test_adjusted),
            "paired_bootstrap_95ci_macro_f1_lift": paired_bootstrap(y_test, test_baseline, test_adjusted),
            "test_cutoff": dataset_info["t_test"],
        },
        "decision": "This is an experiment only. The serving model and metadata were not modified.",
    }
    path = ROOT / "reports" / "class_margin_calibration.json"
    path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))
    print(f"Saved: {path}")


if __name__ == "__main__":
    main()
