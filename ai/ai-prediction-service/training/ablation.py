#!/usr/bin/env python3
"""Controlled comparison of release, commit and issue features.

All variants use the same covered train/test packages, labels, temporal split,
class weights, CV search space and test labels. Writes
reports/feature_ablation.json and reports/FEATURE_ABLATION.md.
"""
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.metrics import accuracy_score, f1_score, precision_recall_fscore_support
from sklearn.model_selection import RandomizedSearchCV, StratifiedGroupKFold
from sklearn.utils.class_weight import compute_sample_weight

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.features import FEATURE_NAMES, LABELS  # noqa: E402

SEED = 42
LABEL_INDEX = {label: index for index, label in enumerate(LABELS)}


def summarize(y_true, y_pred):
    precision, recall, f1, support = precision_recall_fscore_support(
        y_true, y_pred, labels=range(len(LABELS)), zero_division=0)
    return {
        "macro_f1": float(f1_score(y_true, y_pred, average="macro", labels=range(len(LABELS)), zero_division=0)),
        "accuracy": float(accuracy_score(y_true, y_pred)),
        "per_class": {name: {"precision": float(precision[i]), "recall": float(recall[i]),
                              "f1": float(f1[i]), "support": int(support[i])}
                       for i, name in enumerate(LABELS)},
    }


def bootstrap_difference(y, first, second, n=2000):
    rng = np.random.default_rng(SEED)
    values = []
    for _ in range(n):
        ix = rng.integers(0, len(y), len(y))
        values.append(
            f1_score(y[ix], second[ix], average="macro", labels=range(len(LABELS)), zero_division=0)
            - f1_score(y[ix], first[ix], average="macro", labels=range(len(LABELS)), zero_division=0)
        )
    return [float(np.percentile(values, 2.5)), float(np.percentile(values, 97.5))]


def fit_predict(x_train, y_train, x_test, groups):
    space = {
        "max_depth": [2, 3, 4, 5],
        "learning_rate": [0.03, 0.05, 0.1],
        "n_estimators": [100, 200, 300],
        "subsample": [0.8, 1.0],
        "colsample_bytree": [0.8, 1.0],
        "min_child_weight": [1, 3, 5, 10],
        "reg_lambda": [1.0, 5.0, 10.0],
    }
    weights = compute_sample_weight("balanced", y_train)
    base = xgb.XGBClassifier(objective="multi:softprob", num_class=3, tree_method="hist",
                             eval_metric="mlogloss", random_state=SEED, n_jobs=2)
    search = RandomizedSearchCV(
        base, space, n_iter=12, scoring="f1_macro", random_state=SEED,
        cv=StratifiedGroupKFold(5, shuffle=True, random_state=SEED), n_jobs=1, refit=False,
    )
    search.fit(x_train, y_train, sample_weight=weights, groups=groups)
    model = xgb.XGBClassifier(objective="multi:softprob", num_class=3, tree_method="hist",
                              eval_metric="mlogloss", random_state=SEED, n_jobs=2,
                              **search.best_params_)
    model.fit(x_train, y_train, sample_weight=weights)
    return model.predict(x_test), float(search.best_score_), search.best_params_


def main():
    started = time.time()
    csv_options = {"keep_default_na": False, "na_values": [""]}
    train = pd.read_csv(ROOT / "data" / "dataset_train.csv", **csv_options)
    test = pd.read_csv(ROOT / "data" / "dataset_test.csv", **csv_options)
    info = json.loads((ROOT / "data" / "dataset_info.json").read_text(encoding="utf-8"))
    gh_columns = ["commits_12m", "issues_opened_12m", "prs_merged_12m",
                  "release_pr_follow_rate_12m"]  # Require shared signal coverage.
    train = train.loc[train[gh_columns].notna().all(axis=1)].copy()
    test = test.loc[test[gh_columns].notna().all(axis=1)].copy()
    if train.empty or test.empty:
        raise SystemExit("No shared covered rows; run collect_github_activity.py and build_dataset.py first.")

    y_train = train["label"].map(LABEL_INDEX).to_numpy()
    y_test = test["label"].map(LABEL_INDEX).to_numpy()
    groups = train["package"].to_numpy()
    release_names = FEATURE_NAMES[:13]
    commit_names = FEATURE_NAMES[:15]
    issue_names = FEATURE_NAMES[:17]
    merged_pr_names = FEATURE_NAMES[:18]
    all_names = FEATURE_NAMES
    print(f"same rows and labels: train={len(train)} test={len(test)}", flush=True)

    p_release, cv_release, params_release = fit_predict(train[release_names], y_train, test[release_names], groups)
    p_commits, cv_commits, params_commits = fit_predict(train[commit_names], y_train, test[commit_names], groups)
    p_github, cv_github, params_github = fit_predict(train[issue_names], y_train, test[issue_names], groups)
    p_pr, cv_pr, params_pr = fit_predict(train[merged_pr_names], y_train, test[merged_pr_names], groups)
    p_link, cv_link, params_link = fit_predict(train[all_names], y_train, test[all_names], groups)
    metrics = {
        "protocol": {
            "t_train": info["t_train"], "t_test": info["t_test"],
            "label_window_end_test": info["test_label_window_end"],
            "n_train": len(train), "n_test": len(test),
            "target": "Identical labels from dataset_test.csv for both variants; no current deprecated status.",
            "github_coverage_filter": "commits_12m is present in both train and test rows",
        },
        "release_only": {**summarize(y_test, p_release), "cv_macro_f1": cv_release,
                         "best_params": params_release},
        "release_plus_commits": {**summarize(y_test, p_commits), "cv_macro_f1": cv_commits,
                                  "best_params": params_commits},
        "release_commits_plus_issues": {**summarize(y_test, p_github), "cv_macro_f1": cv_github,
                                        "best_params": params_github},
        "release_commits_issues_plus_merged_prs": {**summarize(y_test, p_pr), "cv_macro_f1": cv_pr,
                                                     "best_params": params_pr},
        "release_commits_issues_prs_plus_release_follow_rate": {**summarize(y_test, p_link),
                                                                 "cv_macro_f1": cv_link,
                                                                 "best_params": params_link},
        "commits_minus_release_macro_f1_95ci": bootstrap_difference(y_test, p_release, p_commits),
        "issues_minus_commits_macro_f1_95ci": bootstrap_difference(y_test, p_commits, p_github),
        "merged_prs_added_95ci": bootstrap_difference(y_test, p_github, p_pr),
        "release_follow_rate_added_95ci": bootstrap_difference(y_test, p_pr, p_link),
        "all_github_minus_release_macro_f1_95ci": bootstrap_difference(y_test, p_release, p_github),
    }
    metrics["elapsed_seconds"] = round(time.time() - started, 2)
    (ROOT / "reports" / "feature_ablation.json").write_text(
        json.dumps(metrics, indent=2) + "\n", encoding="utf-8")
    release = metrics["release_only"]
    commits = metrics["release_plus_commits"]
    enriched = metrics["release_commits_plus_issues"]
    merged_pr = metrics["release_commits_issues_plus_merged_prs"]
    follow_rate = metrics["release_commits_issues_prs_plus_release_follow_rate"]
    commit_lo, commit_hi = metrics["commits_minus_release_macro_f1_95ci"]
    issue_lo, issue_hi = metrics["issues_minus_commits_macro_f1_95ci"]
    pr_lo, pr_hi = metrics["merged_prs_added_95ci"]
    rate_lo, rate_hi = metrics["release_follow_rate_added_95ci"]
    md = f"""# Controlled GitHub feature ablation

All variants use the same covered rows, labels, temporal cutoffs, class weights and test set.
Only their input columns differ. Labels for packages without GitHub outcome data are not in this comparison.

| Variant | Macro-F1 | Accuracy | CV macro-F1 | F1 low | F1 medium | F1 high |
|---|---:|---:|---:|---:|---:|---:|
| Release only | {release['macro_f1']:.3f} | {release['accuracy']:.3f} | {release['cv_macro_f1']:.3f} | {release['per_class']['low']['f1']:.3f} | {release['per_class']['medium']['f1']:.3f} | {release['per_class']['high']['f1']:.3f} |
| Release + commits | {commits['macro_f1']:.3f} | {commits['accuracy']:.3f} | {commits['cv_macro_f1']:.3f} | {commits['per_class']['low']['f1']:.3f} | {commits['per_class']['medium']['f1']:.3f} | {commits['per_class']['high']['f1']:.3f} |
| Release + commits + issues | {enriched['macro_f1']:.3f} | {enriched['accuracy']:.3f} | {enriched['cv_macro_f1']:.3f} | {enriched['per_class']['low']['f1']:.3f} | {enriched['per_class']['medium']['f1']:.3f} | {enriched['per_class']['high']['f1']:.3f} |
| Release + commits + issues + merged PRs | {merged_pr['macro_f1']:.3f} | {merged_pr['accuracy']:.3f} | {merged_pr['cv_macro_f1']:.3f} | {merged_pr['per_class']['low']['f1']:.3f} | {merged_pr['per_class']['medium']['f1']:.3f} | {merged_pr['per_class']['high']['f1']:.3f} |
| Release + commits + issues + merged PRs + release follow-through | {follow_rate['macro_f1']:.3f} | {follow_rate['accuracy']:.3f} | {follow_rate['cv_macro_f1']:.3f} | {follow_rate['per_class']['low']['f1']:.3f} | {follow_rate['per_class']['medium']['f1']:.3f} | {follow_rate['per_class']['high']['f1']:.3f} |

Paired bootstrap interval, commits minus release-only macro-F1: [{commit_lo:+.3f}, {commit_hi:+.3f}].
Paired bootstrap interval, issues added to commits: [{issue_lo:+.3f}, {issue_hi:+.3f}].
Paired bootstrap interval, merged PRs added to release + commits + issues: [{pr_lo:+.3f}, {pr_hi:+.3f}].
Paired bootstrap interval, release follow-through added after merged PRs: [{rate_lo:+.3f}, {rate_hi:+.3f}].
Train rows: {len(train)}. Test rows: {len(test)}. Test cutoff: {info['t_test']}.

This is an ablation of features under the current label policy. It does not validate the
label policy itself, nor establish performance for Maven or unseen ecosystems.
"""
    (ROOT / "reports" / "FEATURE_ABLATION.md").write_text(md, encoding="utf-8")
    print(json.dumps({"release_only": release["macro_f1"],
                      "release_plus_commits": commits["macro_f1"],
                      "release_commits_plus_issues": enriched["macro_f1"],
                      "release_commits_issues_plus_merged_prs": merged_pr["macro_f1"],
                      "release_follow_rate_added": follow_rate["macro_f1"],
                      "commits_ci": [commit_lo, commit_hi],
                      "issues_ci": [issue_lo, issue_hi],
                      "merged_prs_ci": [pr_lo, pr_hi],
                      "release_follow_rate_ci": [rate_lo, rate_hi],
                      "elapsed_seconds": metrics["elapsed_seconds"]}, indent=2))


if __name__ == "__main__":
    main()
