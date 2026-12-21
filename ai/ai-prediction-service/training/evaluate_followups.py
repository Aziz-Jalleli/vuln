#!/usr/bin/env python3
"""Follow-up checks on the saved v2 models (diagnostic holdout; read-only, no retraining).

1. release_stop / release_only: performance on packages ACTIVE at T (the useful case) with
   repository-cluster CIs, the stop base rate in that cohort, and a calibration table.
2. class / github_basic: seen repositories vs known-but-unseen repositories vs no repository,
   to measure how much of the 3-class score depends on repository overlap with training.

Usage: python3 training/evaluate_followups.py [--data-dir data/v2] [--models-dir models/v2]
"""
import argparse, json, sys
from pathlib import Path
import numpy as np, pandas as pd, xgboost as xgb
from sklearn.metrics import f1_score

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "training"))
from train_v2 import clusters, cluster_ci, rule_proba, target_rows  # noqa: E402
from app.features import LABELS_V2  # noqa: E402


def load(models_dir, tag, frame, k):
    meta = json.loads((models_dir / f"metadata_{tag}.json").read_text())
    booster = xgb.Booster(); booster.load_model(str(models_dir / f"maintenance_{tag}.json"))
    p = booster.predict(xgb.DMatrix(frame[meta["features"]], feature_names=meta["features"]))
    return meta, (np.c_[1 - p, p] if k == 2 else p)


def macro(y, pred, k):
    return f1_score(y, pred, average="macro", labels=range(k), zero_division=0)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", type=Path, default=ROOT / "data" / "v2")
    ap.add_argument("--models-dir", type=Path, default=ROOT / "models" / "v2")
    ap.add_argument("--bootstrap", type=int, default=1000)
    a = ap.parse_args()
    o = {"keep_default_na": False, "na_values": [""]}
    tr = pd.concat([pd.read_csv(a.data_dir / f"dataset_{n}.csv", **o) for n in ("train", "validation")])
    te = pd.read_csv(a.data_dir / "dataset_test.csv", **o)
    for f in (tr, te): f["repository"] = f["repository"].fillna("").astype(str)
    seen = set(tr["repository"]) - {""}

    # ---- 1. binary, release-only, active at T
    frame, y = target_rows(te, "release_stop")
    meta, p = load(a.models_dir, "release_stop_release_only", frame, 2)
    thr = meta["decision_threshold"]
    pred, rule = (p[:, 1] >= thr).astype(int), rule_proba(frame, 2).argmax(1)
    print(f"== release_stop / release_only, threshold {thr}, diagnostic holdout")
    for name, mask in {"all": np.ones(len(y), bool), "active_at_T": (frame["releases_12m"] >= 1).to_numpy(),
                       "inactive_at_T": (frame["releases_12m"] < 1).to_numpy(),
                       "active_prerelease_heavy(>=0.9)": ((frame["releases_12m"] >= 1) & (frame["prerelease_share_12m"] >= 0.9)).to_numpy(),
                       "active_excl_prerelease_heavy": ((frame["releases_12m"] >= 1) & ~(frame["prerelease_share_12m"] >= 0.9)).to_numpy()}.items():
        if mask.sum() < 50 or len(set(y[mask])) < 2:
            print(f"{name:30s} rows {mask.sum():6d} | too small"); continue
        sub = frame[mask].reset_index(drop=True)
        ci = cluster_ci(y[mask], {"model": pred[mask], "rule": rule[mask]}, clusters(sub), 2, a.bootstrap)
        print(f"{name:30s} rows {mask.sum():6d} | stop rate {y[mask].mean():.3f} | model macro-F1 {macro(y[mask], pred[mask], 2):.3f} "
              f"{np.round(ci['model'], 3).tolist()} | rule {macro(y[mask], rule[mask], 2):.3f} | "
              f"model-rule {np.round(ci['model_minus_rule'], 3).tolist()}")
    print("\ncalibration (10 equal-count bins by predicted P(stop)): mean predicted | observed stop rate | n")
    for label, mask in (("all", np.ones(len(y), bool)), ("active_at_T", (frame['releases_12m'] >= 1).to_numpy())):
        q = pd.qcut(pd.Series(p[mask, 1]).rank(method="first"), 10, labels=False)
        tab = pd.DataFrame({"p": p[mask, 1], "y": y[mask], "bin": q}).groupby("bin").agg(p=("p", "mean"), y=("y", "mean"), n=("y", "size"))
        ece = float((tab["n"] * (tab["p"] - tab["y"]).abs()).sum() / tab["n"].sum())
        print(f"-- {label}: ECE {ece:.3f}")
        for _, r in tab.iterrows(): print(f"   {r['p']:.3f} | {r['y']:.3f} | {int(r['n'])}")

    # ---- 2. class, github_basic, by repository overlap
    frame, y = target_rows(te, "class")
    meta, p = load(a.models_dir, "class_github_basic", frame, 3)
    pred = p.argmax(1)
    repo = frame["repository"]
    cohorts = {"repository seen in training": repo.isin(seen), "repository known but UNSEEN": (repo != "") & ~repo.isin(seen),
               "no repository / no GitHub": repo == ""}
    print("\n== class / github_basic: macro-F1 by repository overlap with training")
    for name, mask in cohorts.items():
        mask = mask.to_numpy()
        if mask.sum() < 50 or len(set(y[mask])) < 2:
            print(f"{name:30s} rows {mask.sum():6d} | too small"); continue
        sub = frame[mask].reset_index(drop=True)
        ci = cluster_ci(y[mask], {"model": pred[mask]}, clusters(sub), 3, min(a.bootstrap, 300))
        print(f"{name:30s} rows {mask.sum():6d} | macro-F1 {macro(y[mask], pred[mask], 3):.3f} {np.round(ci['model'], 3).tolist()} "
              f"| classes {dict(zip(LABELS_V2, np.bincount(y[mask], minlength=3).tolist()))}")


if __name__ == "__main__":
    main()
