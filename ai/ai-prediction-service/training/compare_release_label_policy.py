#!/usr/bin/env python3
"""Compare current activity labels with an interpretable release-only target.

Uses identical rows, features, model parameters, and temporal split for both
policies. It writes diagnostics only and does not replace the deployed model.
"""
import gzip
import json
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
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


def read_release_histories():
    rows = {}
    with gzip.open(ROOT / "data" / "npm_release_history.jsonl.gz", "rt", encoding="utf-8") as stream:
        for line in stream:
            item = json.loads(line)
            if not item.get("error") and item.get("name"):
                rows[item["name"]] = [
                    datetime.fromisoformat(date.replace("Z", "+00:00")).astimezone(timezone.utc)
                    for _version, date in item.get("releases", []) if isinstance(date, str)
                ]
    return rows


def release_label(dates, start, end, frequent_threshold=2):
    count = sum(start < date <= end for date in dates)
    return "low" if count >= frequent_threshold else "medium" if count >= 1 else "high"


def metrics(y, pred):
    precision, recall, f1, support = precision_recall_fscore_support(
        y, pred, labels=range(3), zero_division=0
    )
    return {
        "macro_f1": float(f1_score(y, pred, average="macro", labels=range(3), zero_division=0)),
        "accuracy": float(np.mean(y == pred)),
        "per_class": {
            label: {"precision": float(precision[i]), "recall": float(recall[i]),
                    "f1": float(f1[i]), "support": int(support[i])}
            for i, label in enumerate(LABELS)
        },
        "confusion_matrix_actual_rows_predicted_columns_low_medium_high":
            confusion_matrix(y, pred, labels=range(3)).tolist(),
    }


def fit_oof(x, y, params, groups):
    probabilities = np.zeros((len(y), 3), dtype=float)
    splitter = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=SEED)
    for fold, (fit_idx, val_idx) in enumerate(splitter.split(x, y, groups=groups), 1):
        model = xgb.XGBClassifier(
            objective="multi:softprob", num_class=3, tree_method="hist",
            eval_metric="mlogloss", random_state=SEED, n_jobs=2, **params,
        )
        model.fit(x.iloc[fit_idx], y[fit_idx],
                  sample_weight=compute_sample_weight("balanced", y[fit_idx]))
        probabilities[val_idx] = model.predict_proba(x.iloc[val_idx])
        print(f"OOF fold {fold}/5 complete", flush=True)
    return probabilities.argmax(axis=1)


def main():
    info = json.loads((ROOT / "data" / "dataset_info.json").read_text(encoding="utf-8"))
    metadata = json.loads((ROOT / "models" / "metadata.json").read_text(encoding="utf-8"))
    histories = read_release_histories()
    window = timedelta(days=365)
    t_train = datetime.fromisoformat(info["t_train"]).replace(tzinfo=timezone.utc)
    t_test = datetime.fromisoformat(info["t_test"]).replace(tzinfo=timezone.utc)
    train_end, test_end = t_train + window, t_test + window
    csv_options = {"keep_default_na": False, "na_values": [""]}
    train = pd.read_csv(ROOT / "data" / "dataset_train.csv", **csv_options)
    test = pd.read_csv(ROOT / "data" / "dataset_test.csv", **csv_options)

    # Common rows make this a controlled policy comparison. The candidate policy
    # itself only needs npm release dates, so its potential full-data coverage is
    # reported separately below.
    train["release_label_exactly_one"] = train.apply(
        lambda row: release_label(histories.get(row.package, []),
                                  t_train - window if row.get("snapshot") == "early" else t_train,
                                  t_train if row.get("snapshot") == "early" else train_end), axis=1
    )
    test["release_label_exactly_one"] = test["package"].map(
        lambda name: release_label(histories.get(name, []), t_test, test_end)
    )
    train["release_label_frequency_bands"] = train.apply(
        lambda row: release_label(histories.get(row.package, []),
                                  t_train - window if row.get("snapshot") == "early" else t_train,
                                  t_train if row.get("snapshot") == "early" else train_end,
                                  frequent_threshold=4), axis=1
    )
    test["release_label_frequency_bands"] = test["package"].map(
        lambda name: release_label(histories.get(name, []), t_test, test_end, frequent_threshold=4)
    )
    x_train, x_test = train[FEATURE_NAMES], test[FEATURE_NAMES]
    groups = train["package"].to_numpy()
    policies = {
        "current_activity_policy": (train["label"], test["label"]),
        "release_only_exact_one_candidate": (train["release_label_exactly_one"], test["release_label_exactly_one"]),
        "release_frequency_bands_candidate": (train["release_label_frequency_bands"], test["release_label_frequency_bands"]),
    }
    results = {}
    outputs = {}
    candidate_search = None
    search_space = {
        "max_depth": [2, 3, 4, 5, 6],
        "learning_rate": [0.03, 0.05, 0.1, 0.2],
        "n_estimators": [100, 200, 300, 400],
        "subsample": [0.7, 0.85, 1.0],
        "colsample_bytree": [0.7, 0.85, 1.0],
        "min_child_weight": [1, 3, 5, 10],
        "reg_lambda": [1.0, 5.0, 10.0],
    }
    for name, (train_labels, test_labels) in policies.items():
        y_train = train_labels.map(LABEL_TO_ID).to_numpy()
        y_test = test_labels.map(LABEL_TO_ID).to_numpy()
        params = metadata["best_params"]
        tuning = None
        if name != "current_activity_policy":
            print("Tuning the candidate policy using training folds only...", flush=True)
            search_model = xgb.XGBClassifier(
                objective="multi:softprob", num_class=3, tree_method="hist",
                eval_metric="mlogloss", random_state=SEED, n_jobs=2,
            )
            candidate_search = RandomizedSearchCV(
                search_model, search_space, n_iter=25, scoring="f1_macro",
                random_state=SEED,
                cv=StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=SEED),
                n_jobs=1, refit=False,
            )
            candidate_search.fit(
                x_train, y_train,
                sample_weight=compute_sample_weight("balanced", y_train),
                groups=groups,
            )
            params = candidate_search.best_params_
            tuning = {"cv_macro_f1": float(candidate_search.best_score_), "best_params": params}
            print(f"Candidate best training CV macro-F1: {candidate_search.best_score_:.4f}", flush=True)
        print(f"Running 5-fold OOF for {name}...", flush=True)
        oof_pred = fit_oof(x_train, y_train, params, groups)
        final = xgb.XGBClassifier(
            objective="multi:softprob", num_class=3, tree_method="hist",
            eval_metric="mlogloss", random_state=SEED, n_jobs=2,
            **params,
        )
        final.fit(x_train, y_train,
                  sample_weight=compute_sample_weight("balanced", y_train))
        test_pred = final.predict(x_test)
        results[name] = {
            "train_label_distribution": dict(Counter(train_labels)),
            "test_label_distribution": dict(Counter(test_labels)),
            "tuning_on_training_only": tuning,
            "parameters_used": params,
            "training_oof": metrics(y_train, oof_pred),
            "held_out_test": metrics(y_test, test_pred),
        }
        outputs[name] = (y_test, test_pred)

    # Potential coverage counts for release-only labels, independent of GitHub.
    collected = datetime.fromisoformat(info["collected_at"]).replace(tzinfo=timezone.utc)
    eligible_train = sum(any(date <= t_train for date in dates) for dates in histories.values())
    eligible_test = sum(any(date <= t_test for date in dates) for dates in histories.values())
    distribution_train = {
        "exactly_one_release_variant": dict(Counter(
            release_label(dates, t_train, train_end) for dates in histories.values()
            if any(date <= t_train for date in dates)
        )),
        "frequency_bands_variant": dict(Counter(
            release_label(dates, t_train, train_end, frequent_threshold=4) for dates in histories.values()
            if any(date <= t_train for date in dates)
        )),
    }
    distribution_test = {
        "exactly_one_release_variant": dict(Counter(
            release_label(dates, t_test, collected) for dates in histories.values()
            if any(date <= t_test for date in dates)
        )),
        "frequency_bands_variant": dict(Counter(
            release_label(dates, t_test, collected, frequent_threshold=4) for dates in histories.values()
            if any(date <= t_test for date in dates)
        )),
    }
    agreement = pd.crosstab(test["label"], test["release_label_exactly_one"]).reindex(
        index=LABELS, columns=LABELS, fill_value=0
    )
    report = {
        "candidate_policies": {
            "exactly_one_release_variant": {
                "low": "2 or more npm releases during the following 12 months",
                "medium": "exactly 1 npm release during the following 12 months",
                "high": "0 npm releases during the following 12 months",
            },
            "frequency_bands_variant": {
                "low": "4 or more npm releases during the following 12 months",
                "medium": "1 to 3 npm releases during the following 12 months",
                "high": "0 npm releases during the following 12 months",
            },
            "github_activity_used_in_label": False,
            "dated_deprecation_or_archive_override": False,
        },
        "comparison_design": {
            "same_common_rows_and_features": True,
            "train_rows": int(len(train)),
            "test_rows": int(len(test)),
            "current_policy_parameters_from": metadata["model_version"],
            "candidate_policy_parameters_tuned_on_training_only": True,
            "held_out_test_used_for_tuning": False,
        },
        "same_rows_label_agreement": {
            "train": float(np.mean(train["label"] == train["release_label_exactly_one"])),
            "test": float(np.mean(test["label"] == test["release_label_exactly_one"])),
            "test_cross_tab_actual_current_rows_candidate_columns_low_medium_high": agreement.values.tolist(),
        },
        "results": results,
        "release_only_policy_potential_full_coverage": {
            "eligible_train_packages": int(eligible_train),
            "eligible_test_packages": int(eligible_test),
            "train_label_distribution": dict(distribution_train),
            "test_label_distribution": dict(distribution_test),
            "note": "Potential candidate rows from all histories with releases known by the cutoff; the controlled model comparison above intentionally uses only common existing labeled rows.",
        },
        "interpretation": "Scores are each measured against their own label definition. They are not directly comparable as if the target meaning were unchanged. The release-only policy is clearer for release activity, but does not measure repository maintenance or package safety.",
    }
    out = ROOT / "reports" / "label_policy_comparison.json"
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))
    print(f"Saved: {out}")


if __name__ == "__main__":
    main()
