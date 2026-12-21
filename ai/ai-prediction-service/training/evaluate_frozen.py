#!/usr/bin/env python3
"""Evaluate the FROZEN v2 model on a clean future window, exactly as pre-registered in FROZEN.json.

Refuses to run if the model/metadata hashes changed or the dataset's test period is not the pre-registered T.
Never retrains, re-thresholds or re-calibrates.

Usage: python3 training/evaluate_frozen.py --data-dir data/v2_future [--ecosystem npm|maven]
"""
import argparse, hashlib, json, sys
from pathlib import Path
import numpy as np, pandas as pd, xgboost as xgb
from sklearn.metrics import average_precision_score, brier_score_loss, f1_score

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "training"))
from train_v2 import clusters, cluster_ci, ece, point_metrics, rule_proba  # noqa: E402


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", type=Path, required=True)
    ap.add_argument("--ecosystem", choices=["npm", "maven"], default="npm")
    ap.add_argument("--models-dir", type=Path)
    ap.add_argument("--out-dir", type=Path)
    ap.add_argument("--expected-T", help="override the pre-registered T (tests only)")
    ap.add_argument("--bootstrap", type=int, default=1000)
    a = ap.parse_args()
    suffix = "v2" if a.ecosystem == "npm" else "v2_maven"
    a.models_dir = a.models_dir or ROOT / "models" / suffix
    a.out_dir = a.out_dir or ROOT / "reports" / suffix
    fz = json.loads((a.models_dir / "FROZEN.json").read_text(encoding="utf-8"))
    if fz.get("ecosystem", "npm") != a.ecosystem:
        raise SystemExit(f"REFUSED: frozen model is for {fz.get('ecosystem', 'npm')}, not {a.ecosystem}.")
    tag = fz["model_tag"]
    for key, name in (("model", f"maintenance_{tag}.json"), ("metadata", f"metadata_{tag}.json")):
        if sha(a.models_dir / name) != fz["sha256"][key]:
            raise SystemExit(f"REFUSED: {name} changed since it was frozen.")
    info = json.loads((a.data_dir / "dataset_info_v2.json").read_text(encoding="utf-8"))
    if info.get("ecosystem", "npm") != a.ecosystem:
        raise SystemExit(f"REFUSED: dataset is for {info.get('ecosystem', 'npm')}, not {a.ecosystem}.")
    T = info["periods"]["test"]["T"]
    expected = a.expected_T or fz["first_clean_window"]["T"]
    if T != expected:
        raise SystemExit(f"REFUSED: dataset test period T={T}, pre-registered T={expected}.")
    meta = json.loads((a.models_dir / f"metadata_{tag}.json").read_text(encoding="utf-8"))
    if meta.get("ecosystem", "npm") != a.ecosystem:
        raise SystemExit(f"REFUSED: model metadata is for {meta.get('ecosystem', 'npm')}, not {a.ecosystem}.")
    df = pd.read_csv(a.data_dir / "dataset_test.csv", keep_default_na=False, na_values=[""])
    df["repository"] = df["repository"].fillna("").astype(str)
    y = df["y_release_stop"].to_numpy(int)
    booster = xgb.Booster(); booster.load_model(str(a.models_dir / f"maintenance_{tag}.json"))
    p = booster.predict(xgb.DMatrix(df[meta["features"]], feature_names=meta["features"]))
    pred = (p >= fz["decision_threshold"]).astype(int)
    rule = rule_proba(df, 2).argmax(1)
    act = (df["releases_12m"] >= 1).to_numpy()
    pre = (df["prerelease_share_12m"] >= 0.9).to_numpy()
    cohorts = {"all": np.ones(len(df), bool), "active_at_T": act, "inactive_at_T": ~act,
               "active_prerelease_heavy": act & pre, "active_excl_prerelease_heavy": act & ~pre}
    report = {"frozen_model": fz["model_version"], "ecosystem": a.ecosystem, "T": T, "rows": int(len(df)), "decision_threshold": fz["decision_threshold"],
              "frozen_at": fz["frozen_at"], "cohorts": {}}
    for name, m in cohorts.items():
        if m.sum() < 50 or len(set(y[m])) < 2:
            report["cohorts"][name] = {"rows": int(m.sum()), "note": "too small / one class"}; continue
        sub = df[m].reset_index(drop=True)
        ci = cluster_ci(y[m], {"model": pred[m], "rule": rule[m]}, clusters(sub), 2, a.bootstrap)
        report["cohorts"][name] = {"rows": int(m.sum()), "stop_rate": float(y[m].mean()),
                                   "model": point_metrics(y[m], pred[m], 2, ["continue", "stop"]),
                                   "rule_macro_f1": float(f1_score(y[m], rule[m], average="macro", labels=[0, 1], zero_division=0)),
                                   "model_macro_f1_ci": ci["model"], "model_minus_rule_ci": ci["model_minus_rule"],
                                   "pr_auc": float(average_precision_score(y[m], p[m])), "brier": float(brier_score_loss(y[m], p[m])),
                                   "ece": ece(y[m], p[m])}
    q = pd.qcut(pd.Series(p).rank(method="first"), 10, labels=False)
    report["calibration_all_raw"] = [{"mean_predicted": float(p[q == b].mean()), "observed_stop_rate": float(y[q == b].mean()),
                                      "n": int((q == b).sum())} for b in range(10)]
    prim = report["cohorts"].get("active_at_T", {})
    lo = prim.get("model_minus_rule_ci", [float("nan")])[0]
    report["primary_criterion"] = {"text": fz["protocol"]["primary_criterion"], "lower_ci_bound": lo,
                                   "met": bool(lo > 0)}
    a.out_dir.mkdir(parents=True, exist_ok=True)
    (a.out_dir / f"frozen_evaluation_T{T}.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    lines = [f"# Frozen-model evaluation, T={T}", "", f"Model: `{fz['model_version']}` (frozen {fz['frozen_at']}). "
             f"Rows: {len(df)}. Threshold {fz['decision_threshold']}.", "",
             "| Cohort | Rows | Stop rate | Model macro-F1 | 95% CI | Rule | Model-rule 95% CI | ECE |", "|---|---|---|---|---|---|---|---|"]
    for n, c in report["cohorts"].items():
        if "model" not in c:
            lines.append(f"| {n} | {c['rows']} | {c.get('note','')} | | | | | |"); continue
        lines.append(f"| {n} | {c['rows']} | {c['stop_rate']:.3f} | {c['model']['macro_f1']:.3f} | "
                     f"[{c['model_macro_f1_ci'][0]:.3f}; {c['model_macro_f1_ci'][1]:.3f}] | {c['rule_macro_f1']:.3f} | "
                     f"[{c['model_minus_rule_ci'][0]:+.3f}; {c['model_minus_rule_ci'][1]:+.3f}] | {c['ece']:.3f} |")
    lines += ["", f"**Pre-registered primary criterion** ({fz['protocol']['primary_criterion']}): "
              f"lower bound {lo:+.3f} -> **{'MET' if report['primary_criterion']['met'] else 'NOT MET'}**."]
    (a.out_dir / f"frozen_evaluation_T{T}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
