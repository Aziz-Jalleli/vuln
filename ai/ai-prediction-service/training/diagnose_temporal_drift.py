#!/usr/bin/env python3
"""Read-only comparison of train/test feature drift for the current label policy."""
import json
from pathlib import Path

import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.metrics import f1_score, precision_recall_fscore_support

ROOT = Path(__file__).resolve().parent.parent
FEATURES = [
    "days_since_last_release", "days_since_last_stable_release", "releases_6m",
    "releases_12m", "releases_prev_12m", "releases_trend", "releases_total",
    "age_days", "mean_gap_days", "median_gap_days", "gap_cv", "major_versions",
    "prerelease_share_12m", "commits_12m", "days_since_last_commit",
    "issues_opened_12m", "issues_closed_12m", "prs_merged_12m",
    "release_pr_follow_rate_12m",
]
LABELS = ["low", "medium", "high"]


def psi(train_values, test_values):
    a = np.asarray(train_values, dtype=float)
    b = np.asarray(test_values, dtype=float)
    a_ok, b_ok = a[np.isfinite(a)], b[np.isfinite(b)]
    if not len(a_ok) or not len(b_ok):
        return None
    edges = np.unique(np.quantile(a_ok, [0, .2, .4, .6, .8, 1]))
    bins = np.concatenate(([-np.inf], edges[1:-1], [np.inf])) if len(edges) > 1 else np.array([-np.inf, np.inf])
    train_hist, _ = np.histogram(a_ok, bins=bins)
    test_hist, _ = np.histogram(b_ok, bins=bins)
    train_dist = (train_hist + 1e-6) / (train_hist.sum() + 1e-6 * len(train_hist))
    test_dist = (test_hist + 1e-6) / (test_hist.sum() + 1e-6 * len(test_hist))
    finite_psi = float(np.sum((test_dist - train_dist) * np.log(test_dist / train_dist)))
    # Missingness is a distinct state because XGBoost learns missing-value paths.
    pm_a = float(np.mean(~np.isfinite(a)))
    pm_b = float(np.mean(~np.isfinite(b)))
    return finite_psi + (pm_b - pm_a) * np.log((pm_b + 1e-6) / (pm_a + 1e-6)) if pm_a or pm_b else finite_psi


def feature_summary(train_col, test_col):
    a, b = train_col.to_numpy(dtype=float), test_col.to_numpy(dtype=float)
    a_ok, b_ok = a[np.isfinite(a)], b[np.isfinite(b)]
    if len(a_ok) and len(b_ok):
        pooled_sd = float(np.sqrt((np.var(a_ok, ddof=1) + np.var(b_ok, ddof=1)) / 2)) if min(len(a_ok), len(b_ok)) > 1 else 0
        smd = float((np.mean(b_ok) - np.mean(a_ok)) / pooled_sd) if pooled_sd > 0 else None
        stats = {
            "train_mean": float(np.mean(a_ok)), "test_mean": float(np.mean(b_ok)),
            "train_median": float(np.median(a_ok)), "test_median": float(np.median(b_ok)),
            "train_p90": float(np.quantile(a_ok, .9)), "test_p90": float(np.quantile(b_ok, .9)),
            "standardized_mean_difference_test_minus_train": smd,
        }
    else:
        stats = {"train_mean": None, "test_mean": None, "train_median": None,
                 "test_median": None, "train_p90": None, "test_p90": None,
                 "standardized_mean_difference_test_minus_train": None}
    stats.update({
        "train_missing_rate": float(np.mean(~np.isfinite(a))),
        "test_missing_rate": float(np.mean(~np.isfinite(b))),
        "missing_rate_change_test_minus_train": float(np.mean(~np.isfinite(b)) - np.mean(~np.isfinite(a))),
        "population_stability_index": psi(a, b),
    })
    return stats


def class_metrics(actual, predicted):
    actual = pd.Series(actual).map({label: i for i, label in enumerate(LABELS)}).to_numpy()
    predicted = np.asarray(predicted)
    _, _, f1, support = precision_recall_fscore_support(
        actual, predicted, labels=range(3), zero_division=0
    )
    return {"n": int(len(actual)),
            "macro_f1": float(f1_score(actual, predicted, labels=range(3), average="macro", zero_division=0)),
            "per_class_f1": {label: float(f1[i]) for i, label in enumerate(LABELS)},
            "per_class_support": {label: int(support[i]) for i, label in enumerate(LABELS)}}


def main():
    csv_options = {"keep_default_na": False, "na_values": [""]}
    train_all = pd.read_csv(ROOT / "data" / "dataset_train.csv", **csv_options)
    test = pd.read_csv(ROOT / "data" / "dataset_test.csv", **csv_options)
    # For drift against the test cutoff, compare the most recent training snapshot.
    train = train_all[train_all.snapshot == "train"].copy() if "snapshot" in train_all else train_all
    train[FEATURES] = train[FEATURES].replace([np.inf, -np.inf], np.nan)
    test[FEATURES] = test[FEATURES].replace([np.inf, -np.inf], np.nan)
    all_drift = {name: feature_summary(train[name], test[name]) for name in FEATURES}
    class_drift = {}
    for label in LABELS:
        tr, te = train[train.label == label], test[test.label == label]
        class_drift[label] = {
            "train_rows": int(len(tr)), "test_rows": int(len(te)),
            "features": {name: feature_summary(tr[name], te[name]) for name in FEATURES},
        }
    current_metrics = json.loads((ROOT / "reports" / "metrics.json").read_text(encoding="utf-8"))
    oof = json.loads((ROOT / "reports" / "training_oof_error_analysis.json").read_text(encoding="utf-8"))
    common_packages = set(train.package) & set(test.package)
    shared = train.set_index("package").loc[sorted(common_packages), "label"]
    shared_test = test.set_index("package").loc[sorted(common_packages), "label"]
    label_transitions = pd.crosstab(shared, shared_test).reindex(
        index=LABELS, columns=LABELS, fill_value=0
    )
    model = xgb.XGBClassifier(objective="multi:softprob", num_class=3, tree_method="hist")
    model.load_model(str(ROOT / "models" / "maintenance_risk.json"))
    test_pred = model.predict(test[FEATURES])
    trained_packages = set(train.package)
    in_train = test.package.isin(trained_packages).to_numpy()
    report = {
        "method": "Read-only feature and label distribution comparison; no fitting or tuning performed.",
        "temporal_split": {"train_cutoff": "2024-11-27", "test_cutoff": "2025-11-27"},
        "rows": {"train": int(len(train)), "test": int(len(test)),
                 "unique_train_packages": int(train.package.nunique()),
                 "unique_test_packages": int(test.package.nunique()),
                 "packages_in_both_splits": int(len(common_packages))},
        "label_distribution": {
            split: {label: {"count": int((frame.label == label).sum()),
                            "share": float((frame.label == label).mean())}
                    for label in LABELS}
            for split, frame in [("train", train), ("test", test)]
        },
        "macro_f1_context": {
            "training_oof": float(oof["macro_f1_oof"]),
            "held_out_test": float(current_metrics["test_all"]["xgboost"]["macro_f1"]),
            "test_minus_oof": float(current_metrics["test_all"]["xgboost"]["macro_f1"] - oof["macro_f1_oof"]),
            "per_class_f1_oof": {k: v["f1"] for k, v in oof["per_class"].items()},
            "per_class_f1_test": {k: v["f1"] for k, v in current_metrics["test_all"]["xgboost"]["per_class"].items()},
        },
        "year_to_year_label_transition_for_same_packages": {
            "n_shared_packages": int(len(common_packages)),
            "train_label_rows_test_label_columns_low_medium_high": label_transitions.values.tolist(),
            "same_label_rate": float(np.trace(label_transitions.values) / label_transitions.values.sum()),
            "warning": "These are different future outcome windows one year apart; transitions measure target volatility, not label coding errors.",
        },
        "test_performance_by_package_cohort": {
            "packages_also_present_in_train": class_metrics(test.loc[in_train, "label"], test_pred[in_train]),
            "packages_new_since_train_cutoff": class_metrics(test.loc[~in_train, "label"], test_pred[~in_train]),
        },
        "overall_feature_drift": all_drift,
        "class_conditional_feature_drift": class_drift,
        "interpretation_guidance": {
            "absolute_smd_0_1": "small shift",
            "absolute_smd_0_2": "noticeable shift",
            "psi_above_0_2": "potentially meaningful distribution shift; investigate alongside outcome changes",
            "caution": "Drift metrics are diagnostic signals, not causal proof and not a reason by themselves to change the test set or labels.",
        },
    }
    out = ROOT / "reports" / "temporal_drift_diagnosis.json"
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    top = sorted(all_drift.items(), key=lambda item: item[1]["population_stability_index"] or 0, reverse=True)
    print(json.dumps({
        "rows": report["rows"], "label_distribution": report["label_distribution"],
        "macro_f1_context": report["macro_f1_context"],
        "top_drift_features": [{"feature": name, **value} for name, value in top[:10]],
        "report": str(out),
    }, indent=2))


if __name__ == "__main__":
    main()
