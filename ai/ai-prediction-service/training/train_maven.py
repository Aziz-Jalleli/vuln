#!/usr/bin/env python3
"""Train and evaluate the Maven maintenance model independently of npm."""
import json
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import sklearn
import xgboost as xgb
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import confusion_matrix, f1_score, precision_recall_fscore_support
from sklearn.model_selection import PredefinedSplit, RandomizedSearchCV
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import FunctionTransformer, StandardScaler
from sklearn.utils.class_weight import compute_sample_weight

from app.features import LABELS

ROOT = Path(__file__).resolve().parent.parent
DATA, MODELS, REPORTS = ROOT / "data", ROOT / "models", ROOT / "reports"
SEED = 42
L2I = {label: index for index, label in enumerate(LABELS)}


def signed_log1p(values):
    return np.sign(values) * np.log1p(np.abs(values))


def class_metrics(y, predicted):
    precision, recall, f1, support = precision_recall_fscore_support(
        y, predicted, labels=[0, 1, 2], zero_division=0)
    return {
        "macro_f1": float(f1_score(y, predicted, average="macro", labels=[0, 1, 2], zero_division=0)),
        "accuracy": float(np.mean(y == predicted)),
        "per_class": {LABELS[index]: {"precision": float(precision[index]), "recall": float(recall[index]),
                                      "f1": float(f1[index]), "support": int(support[index])}
                      for index in range(3)},
        "confusion_matrix": confusion_matrix(y, predicted, labels=[0, 1, 2]).tolist(),
    }


def fit_xgb(X, y, weights, params):
    model = xgb.XGBClassifier(objective="multi:softprob", num_class=3, tree_method="hist",
                              eval_metric="mlogloss", random_state=SEED, n_jobs=2, **params)
    return model.fit(X, y, sample_weight=weights)


def main():
    started = time.time()
    info = json.loads((DATA / "dataset_maven_info.json").read_text(encoding="utf-8"))
    train = pd.read_csv(DATA / "dataset_maven_train.csv", keep_default_na=False, na_values=[""])
    test = pd.read_csv(DATA / "dataset_maven_test.csv", keep_default_na=False, na_values=[""])
    features = info["feature_names"]
    if len(train) < 100 or len(test) < 50 or train["repository"].nunique() < 5:
        raise SystemExit("Not enough labeled Maven artifacts/repositories for a meaningful evaluation; collect more data first.")
    if set(train["label"]) != set(LABELS) or set(test["label"]) != set(LABELS):
        raise SystemExit("Both Maven train and temporal test data must contain all three maintenance labels.")

    # Select hyperparameters with a forward-in-time validation: train on the
    # earliest snapshot and validate on the later training snapshot. Keep the
    # final future test period out of all model-selection decisions.
    early = train[train["snapshot"] == "early"]
    recent = train[train["snapshot"] == "train"]
    if early.empty or recent.empty:
        raise SystemExit("Maven training data must contain early and train snapshots for temporal validation.")
    Xearly, yearly = early[features], early["label"].map(L2I).to_numpy()
    Xrecent, yrecent = recent[features], recent["label"].map(L2I).to_numpy()
    Xsearch = pd.concat([Xearly, Xrecent], ignore_index=True)
    ysearch = np.concatenate([yearly, yrecent])
    validation_fold = np.concatenate([np.full(len(early), -1), np.zeros(len(recent))])
    selection_weights = np.concatenate([
        compute_sample_weight("balanced", yearly), np.ones(len(recent), dtype=float)
    ])
    space = {"max_depth": [2, 3, 4, 5], "learning_rate": [0.03, 0.05, 0.1],
             "n_estimators": [100, 200, 300], "subsample": [0.7, 0.85, 1.0],
             "colsample_bytree": [0.7, 0.85, 1.0], "min_child_weight": [1, 3, 5, 10],
             "reg_lambda": [1.0, 5.0, 10.0]}
    base = xgb.XGBClassifier(objective="multi:softprob", num_class=3, tree_method="hist",
                             eval_metric="mlogloss", random_state=SEED, n_jobs=2)
    search = RandomizedSearchCV(base, space, n_iter=20, scoring="f1_macro", random_state=SEED,
                                cv=PredefinedSplit(validation_fold), n_jobs=1, refit=False)
    search.fit(Xsearch, ysearch, sample_weight=selection_weights)

    Xtr, ytr = train[features], train["label"].map(L2I).to_numpy()
    Xte, yte = test[features], test["label"].map(L2I).to_numpy()
    weights = compute_sample_weight("balanced", ytr)
    model = fit_xgb(Xtr, ytr, weights, search.best_params_)
    predicted = model.predict(Xte)

    logistic = make_pipeline(SimpleImputer(strategy="median"), FunctionTransformer(signed_log1p),
                             StandardScaler(), LogisticRegression(class_weight="balanced", max_iter=3000))
    logistic.fit(Xtr, ytr)
    rule_days = test["days_since_last_release"].to_numpy()
    rule = np.where(rule_days >= 730, L2I["high"], np.where(rule_days >= 365, L2I["medium"], L2I["low"]))
    metrics = {"ecosystem": "Maven", "train": class_metrics(ytr, np.full(len(ytr), np.bincount(ytr).argmax())),
               "temporal_test": {"majority": class_metrics(yte, np.full(len(yte), np.bincount(ytr).argmax())),
                                 "release_rule": class_metrics(yte, rule),
                                 "logistic_regression": class_metrics(yte, logistic.predict(Xte)),
                                 "xgboost": class_metrics(yte, predicted)},
               "temporal_validation_macro_f1": float(search.best_score_), "best_params": search.best_params_,
               "test_rows": len(test), "test_artifacts": int(test["package"].nunique()),
               "test_repositories": int(test["repository"].nunique()),
               "repositories_shared_with_train": int(len(set(test["repository"]) & set(train["repository"])))}

    MODELS.mkdir(exist_ok=True)
    REPORTS.mkdir(exist_ok=True)
    model.get_booster().save_model(str(MODELS / "maintenance_risk_maven.json"))
    metadata = {
        "model_version": "xgb-maven-" + info["collected_at"] + "-temporal-v2",
        "trained_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "labels": LABELS, "features": features, "dataset": info,
        "test_macro_f1": metrics["temporal_test"]["xgboost"]["macro_f1"],
        "trained_on": f"Maven artifacts, grouped by upstream repository ({info['train_rows']} labeled snapshots)",
        "versions": {"xgboost": xgb.__version__, "scikit-learn": sklearn.__version__},
        "best_params": search.best_params_,
    }
    (MODELS / "metadata_maven.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
    metrics["elapsed_seconds"] = round(time.time() - started, 1)
    (REPORTS / "metrics_maven.json").write_text(json.dumps(metrics, indent=2) + "\n", encoding="utf-8")
    md = ["# Maven maintenance model evaluation", "",
          "This report evaluates Maven artifacts only. SBOM is a scan input format, not a separate ecosystem.", "",
          f"- Training: {info['train_rows']} snapshots across {info['train_repositories']} upstream repositories.",
          f"- Future temporal test: {info['test_rows']} snapshots across {info['test_repositories']} repositories.",
          f"- Repositories present in both periods: {metrics['repositories_shared_with_train']}.",
          f"- Forward-time validation macro-F1 (early snapshot to later training snapshot): {search.best_score_:.3f}.", "",
          "## Temporal test metrics", "",
          "| Model | Macro-F1 | Accuracy | F1 low | F1 medium | F1 high |", "|---|---:|---:|---:|---:|---:|"]
    for key, name in (("majority", "Majority baseline"), ("release_rule", "Release-gap rule"),
                      ("logistic_regression", "Logistic regression"), ("xgboost", "XGBoost")):
        metric = metrics["temporal_test"][key]
        md.append(f"| {name} | {metric['macro_f1']:.3f} | {metric['accuracy']:.3f} | "
                  f"{metric['per_class']['low']['f1']:.3f} | {metric['per_class']['medium']['f1']:.3f} | "
                  f"{metric['per_class']['high']['f1']:.3f} |")
    md.extend(["", "## Label definition", "",
               "Labels describe observed maintenance during the following 12 months: low = sustained release activity; medium = some activity without sustained releases; high = no observed releases, commits, or issue closures, or a dated archive/deprecation transition. This is not a vulnerability or security-risk label.", ""])
    (REPORTS / "EVALUATION_MAVEN.md").write_text("\n".join(md), encoding="utf-8")
    from write_evaluation_summary import write_summary
    write_summary()
    print(json.dumps({"model": str(MODELS / "maintenance_risk_maven.json"),
                      "report": str(REPORTS / "EVALUATION_MAVEN.md"),
                      "test_macro_f1": metrics["temporal_test"]["xgboost"]["macro_f1"]}, indent=2))


if __name__ == "__main__":
    main()
