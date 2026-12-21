#!/usr/bin/env python3
"""Compact view of reports/v2/metrics_v2.json: paired differences, calibration, and cohorts.
Usage: python3 training/summarize_v2.py [path/to/metrics_v2.json]"""
import json, sys
from pathlib import Path
path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent / "reports/v2/metrics_v2.json"
m = json.loads(path.read_text(encoding="utf-8"))
f = lambda x: f"{x:.3f}"
for tag, run in m["runs"].items():
    print(f"\n=== {tag}")
    for section in ("validation", "diagnostic_holdout"):
        b = run[section]; ci = b.get("cluster_bootstrap_95ci_macro_f1", {})
        for k in ("model_minus_baseline_rule", "model_minus_logistic_regression"):
            if k in ci:
                lo, hi = ci[k]; sig = "clear" if lo > 0 else "NOT clear (CI includes 0)"
                print(f"  {section:19s} {k:34s} [{lo:+.3f}, {hi:+.3f}]  {sig}")
        mm = b["models"]["model"]
        if "brier" in mm:
            print(f"  {section:19s} model Brier {mm['brier']:.3f} | log-loss {mm['log_loss']:.3f} | ROC-AUC {mm['roc_auc']:.3f} | PR-AUC {mm['pr_auc']:.3f}")
    print("  cohorts (diagnostic holdout): rows | model macro-F1 | rule macro-F1")
    for name, c in run["diagnostic_holdout_cohorts"].items():
        if "models" not in c:
            print(f"    {name:42s} {c['rows']:6d} | {c.get('note','')}"); continue
        print(f"    {name:42s} {c['rows']:6d} | {f(c['models']['model']['macro_f1'])} | {f(c['models']['baseline_rule']['macro_f1'])}")
