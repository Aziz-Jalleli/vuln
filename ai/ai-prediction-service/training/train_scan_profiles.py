#!/usr/bin/env python3
"""Train scan-time models using only release-history features.

The scan orchestrator currently sends version history but no GitHub activity.
These profiles avoid training/serving skew while retaining full-feature models
for direct callers that provide complete GitHub signals.
"""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score, precision_recall_fscore_support
from sklearn.utils.class_weight import compute_sample_weight

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.features import LABELS  # noqa: E402

RELEASE_FEATURES = [
    "days_since_last_release", "days_since_last_stable_release", "releases_6m",
    "releases_12m", "releases_prev_12m", "releases_trend", "releases_total",
    "age_days", "mean_gap_days", "median_gap_days", "gap_cv", "major_versions",
    "prerelease_share_12m",
]
GITHUB_FEATURES = ["commits_12m", "days_since_last_commit", "issues_opened_12m",
                   "issues_closed_12m", "prs_merged_12m", "commits_recent_6m",
                   "commits_prior_6m", "issues_opened_recent_6m", "issues_opened_prior_6m",
                   "issues_closed_recent_6m", "issues_closed_prior_6m",
                   "prs_merged_recent_6m", "prs_merged_prior_6m"]
LABEL_TO_ID = {label: i for i, label in enumerate(LABELS)}


def score(y, pred):
    precision, recall, f1, support = precision_recall_fscore_support(
        y, pred, labels=range(3), zero_division=0)
    return {
        "macro_f1": float(f1_score(y, pred, average="macro", labels=range(3), zero_division=0)),
        "accuracy": float(accuracy_score(y, pred)),
        "per_class": {label: {"precision": float(precision[i]), "recall": float(recall[i]),
                               "f1": float(f1[i]), "support": int(support[i])}
                      for i, label in enumerate(LABELS)},
        "confusion_matrix": confusion_matrix(y, pred, labels=range(3)).tolist(),
    }


def train_one(ecosystem, train_path, test_path, metadata_path, model_path, out_meta_path,
              profile="release_only", feature_names=None):
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    train = pd.read_csv(train_path, keep_default_na=False, na_values=[""])
    test = pd.read_csv(test_path, keep_default_na=False, na_values=[""])
    features = feature_names or [name for name in metadata["features"] if name in RELEASE_FEATURES]
    expected = RELEASE_FEATURES if profile == "release_only" else RELEASE_FEATURES + GITHUB_FEATURES
    if features != [name for name in metadata["features"] if name in expected]:
        raise SystemExit(f"Unexpected {profile} feature set for {ecosystem}: {features}")
    y_train = train["label"].map(LABEL_TO_ID).to_numpy()
    y_test = test["label"].map(LABEL_TO_ID).to_numpy()
    model = xgb.XGBClassifier(objective="multi:softprob", num_class=3, tree_method="hist",
                              eval_metric="mlogloss", random_state=42, n_jobs=2,
                              **metadata["best_params"])
    model.fit(train[features], y_train, sample_weight=compute_sample_weight("balanced", y_train))
    metrics = score(y_test, model.predict(test[features]))
    model_path.parent.mkdir(exist_ok=True)
    model.get_booster().save_model(str(model_path))
    model_meta = {
        "model_version": f"xgb-{ecosystem}-{metadata['dataset'].get('collected_at', 'unknown')}-scan-{profile}-v2",
        "trained_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "trained_on": f"{ecosystem} {profile} scan profile ({len(train)} labeled rows)",
        "profile": profile,
        "labels": LABELS,
        "features": features,
        "dataset": metadata.get("dataset"),
        "test_macro_f1": metrics["macro_f1"],
        "metrics": metrics,
        "best_params": metadata["best_params"],
    }
    out_meta_path.write_text(json.dumps(model_meta, indent=2) + "\n", encoding="utf-8")
    return {"ecosystem": ecosystem, "model_version": model_meta["model_version"],
            "train_rows": len(train), "test_rows": len(test), "features": features, **metrics}


def main():
    npm = train_one("npm", ROOT / "data/dataset_train.csv", ROOT / "data/dataset_test.csv",
                    ROOT / "models/metadata.json", ROOT / "models/maintenance_risk_release_only.json",
                    ROOT / "models/metadata_release_only.json")
    npm_metadata = json.loads((ROOT / "models/metadata.json").read_text(encoding="utf-8"))
    npm_github_features = [name for name in npm_metadata["features"]
                           if name in RELEASE_FEATURES + GITHUB_FEATURES]
    npm_github = train_one("npm", ROOT / "data/dataset_train.csv", ROOT / "data/dataset_test.csv",
                           ROOT / "models/metadata.json", ROOT / "models/maintenance_risk_npm_github.json",
                           ROOT / "models/metadata_npm_github.json", profile="github_basic",
                           feature_names=npm_github_features)
    maven = train_one("maven", ROOT / "data/dataset_maven_train.csv", ROOT / "data/dataset_maven_test.csv",
                      ROOT / "models/metadata_maven.json", ROOT / "models/maintenance_risk_maven_release_only.json",
                      ROOT / "models/metadata_maven_release_only.json")
    result = {"scan_profiles": {"npm": npm, "npm_github": npm_github, "maven": maven},
              "feature_policy": "Release-only fallback and GitHub-assisted npm profile matching scan-time inputs."}
    (ROOT / "reports/metrics_scan_profiles.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
