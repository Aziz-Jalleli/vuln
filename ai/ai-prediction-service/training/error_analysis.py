#!/usr/bin/env python3
"""Training-only out-of-fold error analysis; never reads the held-out test set."""
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.metrics import confusion_matrix, f1_score, precision_recall_fscore_support
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.utils.class_weight import compute_sample_weight

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.features import FEATURE_NAMES, LABELS  # noqa: E402

SEED = 42
LABEL_TO_ID = {label: i for i, label in enumerate(LABELS)}


def main():
    started = time.time()
    train = pd.read_csv(ROOT / "data" / "dataset_train.csv", keep_default_na=False, na_values=[""])
    metadata = json.loads((ROOT / "models" / "metadata.json").read_text(encoding="utf-8"))
    x = train[FEATURE_NAMES]
    y = train["label"].map(LABEL_TO_ID).to_numpy()
    oof_prob = np.zeros((len(train), len(LABELS)), dtype=float)
    folds = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=SEED)

    for fold, (fit_idx, val_idx) in enumerate(folds.split(x, y, groups=train["package"]), start=1):
        model = xgb.XGBClassifier(
            objective="multi:softprob", num_class=len(LABELS), tree_method="hist",
            eval_metric="mlogloss", random_state=SEED, n_jobs=2,
            **metadata["best_params"],
        )
        weights = compute_sample_weight("balanced", y[fit_idx])
        model.fit(x.iloc[fit_idx], y[fit_idx], sample_weight=weights)
        oof_prob[val_idx] = model.predict_proba(x.iloc[val_idx])
        print(f"fold {fold}/5 complete", flush=True)

    pred = oof_prob.argmax(axis=1)
    cm = confusion_matrix(y, pred, labels=range(len(LABELS)))
    precision, recall, f1, support = precision_recall_fscore_support(
        y, pred, labels=range(len(LABELS)), zero_division=0
    )
    metrics = {
        "method": "5-fold stratified out-of-fold predictions on training data",
        "seed": SEED,
        "model_version_params_from": metadata["model_version"],
        "n_rows": int(len(train)),
        "macro_f1_oof": float(f1_score(y, pred, average="macro", labels=range(len(LABELS)), zero_division=0)),
        "confusion_matrix_actual_rows_predicted_columns_low_medium_high": cm.tolist(),
        "per_class": {
            label: {"precision": float(precision[i]), "recall": float(recall[i]),
                    "f1": float(f1[i]), "support": int(support[i]),
                    "predicted_count": int((pred == i).sum())}
            for i, label in enumerate(LABELS)
        },
        "medium_errors": {
            "actual_medium_predicted_low": int(cm[LABEL_TO_ID["medium"], LABEL_TO_ID["low"]]),
            "actual_medium_predicted_high": int(cm[LABEL_TO_ID["medium"], LABEL_TO_ID["high"]]),
            "actual_low_predicted_medium": int(cm[LABEL_TO_ID["low"], LABEL_TO_ID["medium"]]),
            "actual_high_predicted_medium": int(cm[LABEL_TO_ID["high"], LABEL_TO_ID["medium"]]),
        },
        "note": "OOF results are training diagnostics, not an independent final performance estimate. The held-out test set was not loaded.",
    }

    report_path = ROOT / "reports" / "training_oof_error_analysis.json"
    csv_path = ROOT / "reports" / "training_oof_predictions.csv"
    (ROOT / "reports").mkdir(exist_ok=True)
    report_path.write_text(json.dumps(metrics, indent=2) + "\n", encoding="utf-8")

    row_columns = ["package"] + (["snapshot"] if "snapshot" in train.columns else []) + ["label", *FEATURE_NAMES]
    rows = train[row_columns].copy()
    rows["predicted_label"] = [LABELS[i] for i in pred]
    rows["correct"] = pred == y
    for i, label in enumerate(LABELS):
        rows[f"probability_{label}"] = oof_prob[:, i]
    rows["error_type"] = np.where(
        rows["correct"], "correct", rows["label"].astype(str) + "_predicted_as_" + rows["predicted_label"]
    )
    rows.sort_values(["correct", "label", "probability_medium"], ascending=[True, True, False]).to_csv(
        csv_path, index=False, encoding="utf-8-sig"
    )
    print(json.dumps(metrics, indent=2))
    print(f"Saved: {report_path}")
    print(f"Saved: {csv_path}")
    print(f"Elapsed: {time.time() - started:.1f}s")


if __name__ == "__main__":
    main()
