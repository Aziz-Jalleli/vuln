#!/usr/bin/env python3
"""Build Maven maintenance snapshots using the shared temporal label policy.

Requires release history plus complete historical GitHub commit and issue
observations. Writes dataset_maven_train.csv and dataset_maven_test.csv.
"""
import gzip
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

from app.features import FEATURE_NAMES, LABEL_WINDOW_DAYS, compute_features, label_outcome, parse_iso

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
# Release-to-PR linkage is currently collected only for npm.
MAVEN_FEATURES = [name for name in FEATURE_NAMES if name != "release_pr_follow_rate_12m"]


def read_jsonl_gz(path):
    rows = {}
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        for line in stream:
            row = json.loads(line)
            key = row.get("name") or row.get("package")
            if row.get("releases"):
                row["releases"] = [(version, parse_iso(published)) for version, published in row["releases"]]
            if not row.get("error") and key:
                rows[key] = row
    return rows


def read_status(path):
    result = {}
    if not path.exists():
        return result
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            row = json.loads(line)
            row["observed_at"] = parse_iso(row["observed_at"])
            result.setdefault(row["package"], []).append(row)
    for rows in result.values():
        rows.sort(key=lambda row: row["observed_at"])
    return result


def transition(snapshots, package, field, start, end):
    rows = snapshots.get(package, [])
    for before, after in zip(rows, rows[1:]):
        when = after["observed_at"]
        if before["observed_at"] <= start < when <= end and before.get(field) is False and after.get(field) is True:
            return True
    return False


def snapshot_rows(history, activity, issues, statuses, at, until, feature_key, future_key):
    rows = []
    for name, package in history.items():
        github = activity.get(name, {})
        issue = issues.get(name, {})
        if not github.get("repository"):
            continue
        features = {**(github.get(feature_key) or {}), **(issue.get(feature_key) or {})}
        vector = compute_features(package["releases"], at, features)
        if vector is None:
            continue
        commits = github.get(future_key[0])
        issue_closures = issue.get(future_key[1])
        if commits is None or issue_closures is None:
            continue
        label = label_outcome(
            package["releases"],
            transition(statuses, name, "deprecated", at, until), at, until,
            future_commits=commits,
            archived_in_window=transition(statuses, name, "archived", at, until),
            future_issues_closed=issue_closures,
        )
        if label is None:
            continue
        rows.append({"package": name, "repository": github["repository"],
                     "snapshot": feature_key.removesuffix("_features"),
                     **{key: vector[key] for key in MAVEN_FEATURES}, "label": label})
    return rows


def main():
    meta = json.loads((DATA / "collection_meta.json").read_text(encoding="utf-8"))
    collected = datetime.fromisoformat(meta["collected_at"]).replace(tzinfo=timezone.utc)
    window = timedelta(days=LABEL_WINDOW_DAYS)
    t_train, t_test = collected - 2 * window, collected - window
    t_early = t_train - window
    history = read_jsonl_gz(DATA / "maven_release_history.jsonl.gz")
    activity = read_jsonl_gz(DATA / "github_activity_maven.jsonl.gz")
    issues = read_jsonl_gz(DATA / "github_issues_maven.jsonl.gz")
    statuses = read_status(DATA / "maintenance_status_snapshots_maven.jsonl")

    early = snapshot_rows(history, activity, issues, statuses, t_early, t_train,
                          "early_features", ("early_future_commits", "early_future_issues_closed"))
    train_recent = snapshot_rows(history, activity, issues, statuses, t_train, t_train + window,
                                 "train_features", ("train_future_commits", "train_future_issues_closed"))
    test = snapshot_rows(history, activity, issues, statuses, t_test, collected,
                         "test_features", ("test_future_commits", "test_future_issues_closed"))
    train = pd.DataFrame(early + train_recent)
    test = pd.DataFrame(test)
    columns = ["package", "repository", "snapshot", *MAVEN_FEATURES, "label"]
    train = train.reindex(columns=columns)
    test = test.reindex(columns=columns)
    train.to_csv(DATA / "dataset_maven_train.csv", index=False)
    test.to_csv(DATA / "dataset_maven_test.csv", index=False)
    info = {
        "ecosystem": "Maven", "collected_at": collected.date().isoformat(),
        "train_rows": len(train), "test_rows": len(test),
        "train_artifacts": int(train["package"].nunique()), "test_artifacts": int(test["package"].nunique()),
        "train_repositories": int(train["repository"].nunique()), "test_repositories": int(test["repository"].nunique()),
        "train_labels": train["label"].value_counts().to_dict(),
        "test_labels": test["label"].value_counts().to_dict(),
        "feature_names": MAVEN_FEATURES,
        "label_policy": "Shared 12-month maintenance outcome policy; only rows with complete future commit and issue observations are retained.",
    }
    (DATA / "dataset_maven_info.json").write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(info, indent=2))


if __name__ == "__main__":
    main()
