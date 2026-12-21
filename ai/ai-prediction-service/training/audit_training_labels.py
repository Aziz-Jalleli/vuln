#!/usr/bin/env python3
"""Audit OOF mistakes against the recorded 12-month outcomes and label policy."""
import csv
import gzip
import json
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.features import LABEL_WINDOW_DAYS, parse_iso  # noqa: E402
from training.build_dataset import (load_github_activity, load_issue_activity,
                                   load_packages, load_status_snapshots,
                                   status_changed_in_window)  # noqa: E402


def main():
    info = json.loads((ROOT / "data" / "dataset_info.json").read_text(encoding="utf-8"))
    collected = datetime.fromisoformat(info["collected_at"]).replace(tzinfo=timezone.utc)
    windows = {
        "early": (collected - timedelta(days=3 * LABEL_WINDOW_DAYS),
                  collected - timedelta(days=2 * LABEL_WINDOW_DAYS)),
        "train": (collected - timedelta(days=2 * LABEL_WINDOW_DAYS),
                  collected - timedelta(days=LABEL_WINDOW_DAYS)),
    }
    packages, _ = load_packages(collected)
    github, issues = load_github_activity(), load_issue_activity()
    snapshots = load_status_snapshots()
    data_by_key = {}
    for package in packages:
        name = package["name"]
        for snapshot, (start, end) in windows.items():
            if not any(when <= start for _, when in package["releases"]):
                continue
            commits_key = "early_future_commits" if snapshot == "early" else "train_future_commits"
            issues_key = "early_future_issues_closed" if snapshot == "early" else "train_future_issues_closed"
            commits = github.get(name, {}).get(commits_key)
            closures = issues.get(name, {}).get(issues_key)
            if commits is None or closures is None:
                continue
            n_releases = sum(start < when <= end for _, when in package["releases"])
            deprecated = status_changed_in_window(snapshots, name, "deprecated", start, end)
            archived = status_changed_in_window(snapshots, name, "archived", start, end)
            if deprecated or archived:
                bucket = "dated deprecated/archive transition => high"
            elif n_releases >= 2:
                bucket = "2+ releases => low"
            elif n_releases == 1 and (commits >= 12 or closures >= 3):
                bucket = "1 release + sustained commits/issues => low"
            elif n_releases == 0 and commits == 0 and closures == 0:
                bucket = "no releases/commits/closures => high"
            elif n_releases == 0:
                bucket = "no release + some commits/closures => medium"
            elif n_releases == 1:
                bucket = "1 release + no sustained repo activity => medium"
            else:
                bucket = "unexpected policy branch"
            data_by_key[(name, snapshot)] = {
                "future_releases_12m": n_releases,
                "future_commits_12m": commits,
                "future_issues_closed_12m": closures,
                "dated_deprecated_transition": deprecated,
                "dated_archived_transition": archived,
                "policy_branch": bucket,
            }

    csv_options = {"keep_default_na": False, "na_values": [""]}
    source = pd.read_csv(ROOT / "data" / "dataset_train.csv", **csv_options)
    oof = pd.read_csv(ROOT / "reports" / "training_oof_predictions.csv", **csv_options)
    keys = ["package", "snapshot"] if "snapshot" in source.columns and "snapshot" in oof.columns else ["package"]
    joined = oof.merge(source[[*keys, "label"]], on=keys,
                       suffixes=("_oof", "_dataset"), validate="one_to_one")
    label_mismatch = joined[joined["label_oof"] != joined["label_dataset"]]
    joined["true_label"] = joined["label_dataset"]
    joined["policy_branch"] = joined.apply(
        lambda row: data_by_key.get((row["package"], row.get("snapshot", "train")), {}).get("policy_branch", "missing source record"),
        axis=1,
    )
    counts = Counter((r["true_label"], r["predicted_label"], r["policy_branch"]) for _, r in joined.iterrows())

    samples = []
    mistakes = joined[joined["true_label"] != joined["predicted_label"]].copy()
    mistakes["predicted_probability"] = mistakes.apply(lambda r: r[f"probability_{r['predicted_label']}"], axis=1)
    for (actual, predicted), group in mistakes.groupby(["true_label", "predicted_label"], sort=True):
        # Highest-confidence errors are the most useful cases for checking the policy/model mismatch.
        group = group.sort_values("predicted_probability", ascending=False).head(8)
        for _, row in group.iterrows():
            outcome = data_by_key.get((row["package"], row.get("snapshot", "train")), {})
            samples.append({
                "package": row["package"], "actual_label": actual,
                **({"snapshot": row["snapshot"]} if "snapshot" in row.index else {}),
                "oof_predicted_label": predicted,
                "predicted_probability": row["predicted_probability"],
                **outcome,
            })
    sample_path = ROOT / "reports" / "training_label_audit_samples.csv"
    pd.DataFrame(samples).to_csv(sample_path, index=False, encoding="utf-8-sig")

    summary = {
        "training_rows": int(len(source)),
        "labels_recomputed_from_raw_sources_match_dataset": bool(label_mismatch.empty),
        "label_mismatches": int(len(label_mismatch)),
        "policy_branch_counts_by_true_and_oof_label": {
            f"{actual}_predicted_{predicted}": dict(Counter({branch: n for (a, p, branch), n in counts.items() if a == actual and p == predicted}))
            for actual, predicted in sorted(set((a, p) for a, p, _ in counts))
        },
        "sample_rows_written": len(samples),
        "sample_method": "Up to 8 highest-confidence OOF mistakes for each actual-to-predicted class pair; values come from future outcome windows and are only used to audit labels.",
        "note": "The policy deterministically defines these labels. Agreement confirms implementation consistency, not that the policy is a perfect measure of real-world maintenance quality.",
    }
    report_path = ROOT / "reports" / "training_label_audit.json"
    report_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    print(f"Saved: {report_path}")
    print(f"Saved: {sample_path}")


if __name__ == "__main__":
    main()
