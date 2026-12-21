#!/usr/bin/env python3
"""Nested CV estimate for the current activity label policy (training data only)."""
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.metrics import confusion_matrix, f1_score, precision_recall_fscore_support
from sklearn.model_selection import RandomizedSearchCV, StratifiedGroupKFold
from sklearn.utils.class_weight import compute_sample_weight

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.features import FEATURE_NAMES, LABELS  # noqa: E402

SEED = 42
LABEL_TO_ID = {label: i for i, label in enumerate(LABELS)}
SPACE = {
    "max_depth": [2, 3, 4, 5, 6], "learning_rate": [0.03, 0.05, 0.1, 0.2],
    "n_estimators": [100, 200, 300, 400], "subsample": [0.7, 0.85, 1.0],
    "colsample_bytree": [0.7, 0.85, 1.0], "min_child_weight": [1, 3, 5, 10],
    "reg_lambda": [1.0, 5.0, 10.0],
}


def main():
    started = time.time()
    data = pd.read_csv(ROOT / "data" / "dataset_train.csv", keep_default_na=False, na_values=[""])
    x, y = data[FEATURE_NAMES], data.label.map(LABEL_TO_ID).to_numpy()
    groups = data["package"].to_numpy()
    outer = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=SEED + 1)
    oof_pred = np.full(len(data), -1, dtype=int)
    folds = []
    for fold, (fit_idx, val_idx) in enumerate(outer.split(x, y, groups=groups), 1):
        model = xgb.XGBClassifier(
            objective="multi:softprob", num_class=3, tree_method="hist",
            eval_metric="mlogloss", random_state=SEED, n_jobs=2,
        )
        inner = RandomizedSearchCV(
            model, SPACE, n_iter=8, scoring="f1_macro", random_state=SEED + fold,
            cv=StratifiedGroupKFold(n_splits=4, shuffle=True, random_state=SEED + fold),
            n_jobs=1, refit=False,
        )
        weights = compute_sample_weight("balanced", y[fit_idx])
        inner.fit(x.iloc[fit_idx], y[fit_idx], sample_weight=weights, groups=groups[fit_idx])
        best = xgb.XGBClassifier(
            objective="multi:softprob", num_class=3, tree_method="hist",
            eval_metric="mlogloss", random_state=SEED, n_jobs=2,
            **inner.best_params_,
        )
        best.fit(x.iloc[fit_idx], y[fit_idx], sample_weight=weights)
        pred = best.predict(x.iloc[val_idx])
        oof_pred[val_idx] = pred
        fold_f1 = float(f1_score(y[val_idx], pred, average="macro", labels=range(3), zero_division=0))
        folds.append({"fold": fold, "n_validation": int(len(val_idx)),
                      "inner_best_cv_macro_f1": float(inner.best_score_),
                      "outer_validation_macro_f1": fold_f1,
                      "best_params": inner.best_params_})
        print(f"outer fold {fold}/5 complete; nested validation macro-F1={fold_f1:.4f}", flush=True)

    precision, recall, f1, support = precision_recall_fscore_support(
        y, oof_pred, labels=range(3), zero_division=0
    )
    summary = {
        "method": "5-fold outer CV; each outer training fold tuned independently with 4-fold inner CV, 8 randomized parameter draws",
        "seed": SEED + 1,
        "n_rows": int(len(data)),
        "nested_oof_macro_f1": float(f1_score(y, oof_pred, average="macro", labels=range(3), zero_division=0)),
        "confusion_matrix_actual_rows_predicted_columns_low_medium_high": confusion_matrix(y, oof_pred, labels=range(3)).tolist(),
        "per_class": {
            label: {"precision": float(precision[i]), "recall": float(recall[i]),
                    "f1": float(f1[i]), "support": int(support[i])}
            for i, label in enumerate(LABELS)
        },
        "outer_folds": folds,
        "comparison": {
            "previous_non_nested_oof_macro_f1": 0.7938623924240784,
            "previous_best_search_cv_macro_f1": 0.8027,
            "nested_minus_non_nested_oof": float(f1_score(y, oof_pred, average="macro", labels=range(3), zero_division=0) - 0.7938623924240784),
            "note": "Nested CV is a more honest training-only estimate after hyperparameter selection. The temporal held-out test remains the final generalization measure.",
        },
        "elapsed_seconds": round(time.time() - started, 2),
        "held_out_test_loaded": False,
    }
    (ROOT / "reports" / "nested_cv_diagnostic.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(summary, indent=2))
    print("Saved: reports/nested_cv_diagnostic.json")


if __name__ == "__main__":
    main()
