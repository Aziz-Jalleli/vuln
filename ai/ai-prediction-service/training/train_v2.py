#!/usr/bin/env python3
"""Forward-time training and evaluation for the v2 maintenance targets.

Protocol (fixed in code BEFORE any holdout number is computed):
  1. Fit every predefined candidate on the EARLY period only.
  2. Select the candidate on the VALIDATION period (3-class: macro-F1; binary: log-loss).
     Ties go to the earlier candidate in CANDIDATES. The binary decision threshold is chosen
     on validation to maximise balanced accuracy.
  3. Refit the selected candidate on EARLY+VALIDATION and score the DIAGNOSTIC HOLDOUT once.
     The holdout was inspected in earlier experiments: it is diagnostic, never "test" proof.
  4. Confidence intervals: cluster bootstrap by GitHub repository (package when repo unknown).

Targets: release_stop (binary, all rows) and class (3-class, rows with y_class).
Profiles: release_only (scan-time fallback), github_basic, full.
Outputs go to models/v2 and reports/v2; v1 artifacts are never modified.

Usage: python3 training/train_v2.py [--data-dir data/v2] [--bootstrap 1000]
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import warnings
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import sklearn
import xgboost as xgb
from sklearn.impute import SimpleImputer
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (average_precision_score, balanced_accuracy_score, brier_score_loss,
                             confusion_matrix, f1_score, log_loss, precision_recall_fscore_support,
                             roc_auc_score)
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import FunctionTransformer, StandardScaler
from sklearn.utils.class_weight import compute_sample_weight

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.calibration import apply_calibration, _logit  # noqa: E402
from app.confidence import check_coverage, fit_conformal  # noqa: E402
from app.features import (FEATURE_LABELS, FEATURE_PROFILES, LABEL_POLICY_VERSION, LABELS_V2,  # noqa: E402
                          OUTCOME_COLUMNS)

SEED = 42
CANDIDATES = [  # predefined; no random search, no tuning on the holdout
    {"max_depth": 3, "learning_rate": 0.05, "n_estimators": 200, "min_child_weight": 5, "subsample": 0.85, "colsample_bytree": 0.85, "reg_lambda": 5.0},
    {"max_depth": 4, "learning_rate": 0.05, "n_estimators": 300, "min_child_weight": 5, "subsample": 0.85, "colsample_bytree": 0.85, "reg_lambda": 5.0},
    {"max_depth": 6, "learning_rate": 0.03, "n_estimators": 300, "min_child_weight": 3, "subsample": 0.7, "colsample_bytree": 1.0, "reg_lambda": 10.0},
    {"max_depth": 2, "learning_rate": 0.1, "n_estimators": 150, "min_child_weight": 10, "subsample": 1.0, "colsample_bytree": 1.0, "reg_lambda": 1.0},
    {"max_depth": 5, "learning_rate": 0.03, "n_estimators": 400, "min_child_weight": 10, "subsample": 0.7, "colsample_bytree": 0.7, "reg_lambda": 10.0},
]
TARGETS = {
    "release_stop": {"column": "y_release_stop", "labels": ["continue", "stop"], "k": 2,
                     "selection_metric": "validation log-loss (lower is better)"},
    "class": {"column": "y_class", "labels": LABELS_V2, "k": 3,
              "selection_metric": "validation macro-F1 (higher is better)"},
}


def signed_log1p(x):
    return np.sign(x) * np.log1p(np.abs(x))


def load(data_dir: Path):
    opts = {"keep_default_na": False, "na_values": [""]}
    frames = {n: pd.read_csv(data_dir / f"dataset_{n}.csv", **opts) for n in ("train", "validation", "test")}
    for f in frames.values():
        f["repository"] = f["repository"].fillna("").astype(str)
    info = json.loads((data_dir / "dataset_info_v2.json").read_text(encoding="utf-8"))
    if info["label_policy_version"] != LABEL_POLICY_VERSION:
        raise SystemExit("Dataset was built with a different label policy version.")
    return frames, info


def target_rows(frame, target):
    spec = TARGETS[target]
    if target == "class":
        frame = frame[frame["y_class"].notna()]
    y = (frame["y_class"].map({l: i for i, l in enumerate(LABELS_V2)}) if target == "class"
         else frame["y_release_stop"]).astype(int).to_numpy()
    return frame.reset_index(drop=True), y


def make_model(kind, params, k):
    if kind == "xgb":
        extra = {"objective": "multi:softprob", "num_class": k} if k > 2 else {"objective": "binary:logistic"}
        return xgb.XGBClassifier(tree_method="hist", eval_metric="mlogloss" if k > 2 else "logloss",
                                 random_state=SEED, n_jobs=2, **extra, **params)
    return make_pipeline(SimpleImputer(strategy="median"), FunctionTransformer(signed_log1p), StandardScaler(),
                         LogisticRegression(class_weight="balanced" if k > 2 else None, max_iter=3000))


def fit_proba(kind, params, X_fit, y_fit, X_eval, k):
    model = make_model(kind, params, k)
    if kind == "xgb" and k > 2:
        model.fit(X_fit, y_fit, sample_weight=compute_sample_weight("balanced", y_fit))
    else:
        model.fit(X_fit, y_fit)
    return model, model.predict_proba(X_eval)


def rule_proba(frame, k):
    stable = frame["days_since_last_stable_release"].fillna(1e9).to_numpy()
    if k == 2:
        p = (stable >= 365).astype(float)
        return np.c_[1 - p, p]
    idx = np.where(stable < 365, 0, np.where(stable >= 730, 2, 1))
    return np.eye(3)[idx]


def decide(proba, k, threshold):
    return (proba[:, 1] >= threshold).astype(int) if k == 2 else proba.argmax(axis=1)


def best_threshold(y, p):
    grid = np.round(np.arange(0.05, 0.951, 0.01), 2)
    scores = [balanced_accuracy_score(y, (p >= t).astype(int)) for t in grid]
    return float(grid[int(np.argmax(scores))])  # first maximum: deterministic


def point_metrics(y, pred, k, labels):
    pr, rc, f1, sup = precision_recall_fscore_support(y, pred, labels=range(k), zero_division=0)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        bal = balanced_accuracy_score(y, pred)
    return {"macro_f1": float(f1_score(y, pred, average="macro", labels=range(k), zero_division=0)),
            "balanced_accuracy": float(bal), "accuracy": float((y == pred).mean()),
            "per_class": {labels[i]: {"precision": float(pr[i]), "recall": float(rc[i]),
                                       "f1": float(f1[i]), "support": int(sup[i])} for i in range(k)},
            "confusion_matrix_rows_actual_cols_predicted": confusion_matrix(y, pred, labels=range(k)).tolist()}


def prob_metrics(y, proba, k):
    out = {}
    try:
        out["log_loss"] = float(log_loss(y, np.clip(proba, 1e-12, 1), labels=list(range(k))))
        if k == 2 and len(set(y)) == 2:
            out.update(roc_auc=float(roc_auc_score(y, proba[:, 1])),
                       pr_auc=float(average_precision_score(y, proba[:, 1])),
                       brier=float(brier_score_loss(y, proba[:, 1])))
    except ValueError:
        pass
    return out


def ece(y, p, bins=10):
    """Expected calibration error with equal-count bins."""
    order = np.argsort(p, kind="stable")
    parts = np.array_split(order, bins)
    return float(sum(len(ix) * abs(p[ix].mean() - y[ix].mean()) for ix in parts) / len(y))


def calib_metrics(y, p):
    return {"log_loss": float(log_loss(y, np.clip(p, 1e-12, 1 - 1e-12), labels=[0, 1])),
            "brier": float(brier_score_loss(y, p)), "ece_10_equal_count_bins": ece(y, p)}


def fit_calibrator(method, p, y):
    if method == "platt":
        lr = LogisticRegression(C=1e6, max_iter=1000).fit(_logit(p).reshape(-1, 1), y)
        return {"method": "platt", "coef": float(lr.coef_[0, 0]), "intercept": float(lr.intercept_[0])}
    if method == "isotonic":
        iso = IsotonicRegression(y_min=0.0, y_max=1.0, out_of_bounds="clip").fit(p, y)
        return {"method": "isotonic", "x": iso.X_thresholds_.tolist(), "y": iso.y_thresholds_.tolist()}
    return {"method": "raw"}


CALIBRATION_MIN_GAIN = 0.002   # predefined: a calibrator must beat raw validation log-loss by this much


def select_calibration(y, p, frame):
    """Choose raw / platt / isotonic by repository-grouped cross-validated log-loss ON VALIDATION ONLY."""
    key = group_key(frame)
    groups = pd.factorize(key)[0]
    methods = ["raw", "platt", "isotonic"]
    oof = {m: np.zeros(len(y)) for m in methods}
    for fit_idx, ev_idx in GroupKFold(n_splits=5).split(p, y, groups):
        for m in methods:
            oof[m][ev_idx] = apply_calibration(fit_calibrator(m, p[fit_idx], y[fit_idx]), p[ev_idx])
    scores = {m: calib_metrics(y, oof[m]) for m in methods}
    chosen = "raw"
    for m in ("platt", "isotonic"):
        if scores[m]["log_loss"] < scores[chosen]["log_loss"] - CALIBRATION_MIN_GAIN:
            chosen = m
    return {"validation_cv": scores, "selected": chosen, "min_gain_required": CALIBRATION_MIN_GAIN}, fit_calibrator(chosen, p, y)


def group_key(frame):
    """Correlation group: repository; else the Maven groupId (sibling artifacts release together); else the package."""
    has_colon = frame["package"].str.contains(":", regex=False)
    fallback = ("pkg:" + frame["package"]).where(~has_colon, "grp:" + frame["package"].str.split(":").str[0])
    return frame["repository"].where(frame["repository"] != "", fallback)


def clusters(frame):
    key = group_key(frame)
    codes, _ = pd.factorize(key)
    order = np.argsort(codes, kind="stable")
    bounds = np.flatnonzero(np.diff(codes[order])) + 1
    return np.split(order, bounds)


def cluster_ci(y, preds: dict, groups, k, n, seed=SEED):
    """95% CI on macro-F1 (and paired differences vs 'baseline') resampling whole repositories."""
    rng = np.random.default_rng(seed)
    names = list(preds)
    scores = {m: [] for m in names}
    for _ in range(n):
        pick = rng.integers(0, len(groups), len(groups))
        idx = np.concatenate([groups[i] for i in pick])
        for m in names:
            scores[m].append(f1_score(y[idx], preds[m][idx], average="macro", labels=range(k), zero_division=0))
    ci = {m: [float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))] for m, v in scores.items()}
    if "model" in scores:
        for m in names:
            if m != "model":
                d = np.array(scores["model"]) - np.array(scores[m])
                ci[f"model_minus_{m}"] = [float(np.percentile(d, 2.5)), float(np.percentile(d, 97.5))]
    return ci


def evaluate_block(frame, y, proba_by_model, k, labels, thresholds, n_boot, with_ci=True):
    preds = {m: decide(p, k, thresholds.get(m, 0.5)) for m, p in proba_by_model.items()}
    block = {"rows": int(len(y)), "models": {}}
    for m, p in proba_by_model.items():
        block["models"][m] = {**point_metrics(y, preds[m], k, labels), **prob_metrics(y, p, k)}
    if with_ci and n_boot and len(y) > 0:
        block["cluster_bootstrap_95ci_macro_f1"] = cluster_ci(y, preds, clusters(frame), k, n_boot)
        block["n_clusters"] = len(clusters(frame))
    return block


def ranking_report(y, p, fractions=(0.05, 0.10, 0.20)):
    """Does the model put the packages that really stop at the top? Precision among the top-x% highest scores, and the
    lift over the base rate. Brier skill: 1 - Brier / Brier of always predicting the base rate (0 = no skill)."""
    y, p = np.asarray(y, int), np.asarray(p, float)
    base = float(y.mean())
    order = np.argsort(-p, kind="stable")
    out = {"rows": int(len(y)), "base_stop_rate": base, "top": {}}
    for f in fractions:
        n = max(1, int(round(f * len(y))))
        prec = float(y[order[:n]].mean())
        out["top"][f"{int(f * 100)}%"] = {"n": n, "precision": prec, "lift": prec / base if base > 0 else None}
    b_model, b_base = float(brier_score_loss(y, p)), float(brier_score_loss(y, np.full(len(y), base)))
    out["brier_skill_vs_base_rate"] = 1.0 - b_model / b_base if b_base > 0 else None
    return out


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data" / "v2")
    parser.add_argument("--models-dir", type=Path, default=ROOT / "models" / "v2")
    parser.add_argument("--reports-dir", type=Path, default=ROOT / "reports" / "v2")
    parser.add_argument("--bootstrap", type=int, default=1000)
    args = parser.parse_args()
    started = time.time()
    frames, info = load(args.data_dir)
    args.models_dir.mkdir(parents=True, exist_ok=True)
    args.reports_dir.mkdir(parents=True, exist_ok=True)
    train_repos = {r for n in ("train", "validation") for r in frames[n]["repository"] if r}
    results = {"label_policy_version": LABEL_POLICY_VERSION, "protocol": __doc__.split("Targets:")[0].strip(),
               "dataset": {k: info[k] for k in ("collected_at", "periods", "roles", "splits", "exclusions_by_reason",
                                                  "label_changes_v1_to_v2", "input_sha256")},
               "candidates": CANDIDATES, "runs": {}}
    for target, spec in TARGETS.items():
        k, labels = spec["k"], spec["labels"]
        tr, ytr = target_rows(frames["train"], target)
        va, yva = target_rows(frames["validation"], target)
        te, yte = target_rows(frames["test"], target)
        for d, name in ((ytr, "train"), (yva, "validation"), (yte, "test")):
            if len(set(d)) < k:
                raise SystemExit(f"{target}/{name}: not every class is present ({sorted(set(d))}).")
        for profile, features in FEATURE_PROFILES.items():
            assert not set(features) & set(OUTCOME_COLUMNS)
            if not set(features) <= set(frames["train"].columns):
                print(f"skip {target}/{profile}: dataset was built without {sorted(set(features) - set(frames['train'].columns))}; "
                      "rebuild it with training/build_dataset_v2.py", flush=True)
                continue
            run = {"target": target, "profile": profile, "features": features,
                   "selection_rule": spec["selection_metric"], "validation_candidates": []}
            # ---- selection on validation (fit on early only)
            best = None
            for i, params in enumerate(CANDIDATES):
                _, p = fit_proba("xgb", params, tr[features], ytr, va[features], k)
                lg = float(log_loss(yva, np.clip(p, 1e-12, 1), labels=list(range(k))))
                score = (-lg) if k == 2 else float(f1_score(yva, p.argmax(1), average="macro", labels=range(k), zero_division=0))
                run["validation_candidates"].append({"index": i, "params": params, "score_for_selection": score,
                                                      "validation_log_loss": lg})
                if best is None or score > best[0]:
                    best = (score, i, params, p)
            _, idx, params, p_val_model = best
            run["selected_candidate_index"], run["selected_params"] = idx, params
            threshold = best_threshold(yva, p_val_model[:, 1]) if k == 2 else None
            run["decision_threshold_chosen_on_validation"] = threshold
            calibrator = None
            if k == 2:
                run["calibration"], calibrator = select_calibration(yva, p_val_model[:, 1], va)
            thr = {"model": threshold or 0.5, "baseline_rule": 0.5, "logistic_regression": threshold or 0.5}
            # ---- validation report (early-fit models)
            lr_model, p_val_lr = fit_proba("lr", {}, tr[features], ytr, va[features], k)
            run["validation"] = evaluate_block(
                va, yva, {"model": p_val_model, "baseline_rule": rule_proba(va, k), "logistic_regression": p_val_lr},
                k, labels, thr, args.bootstrap)
            if k == 2:  # threshold for LR on validation, for a fair baseline
                thr["logistic_regression"] = best_threshold(yva, p_val_lr[:, 1])
                run["validation"] = evaluate_block(
                    va, yva, {"model": p_val_model, "baseline_rule": rule_proba(va, k), "logistic_regression": p_val_lr},
                    k, labels, thr, args.bootstrap)
            run["validation"]["role"] = "model selection period (not a test result)"
            # ---- refit on early+validation, score diagnostic holdout once
            fit = pd.concat([tr, va], ignore_index=True)
            yfit = np.concatenate([ytr, yva])
            final, p_te = fit_proba("xgb", params, fit[features], yfit, te[features], k)
            _, p_te_lr = fit_proba("lr", {}, fit[features], yfit, te[features], k)
            run["diagnostic_holdout"] = evaluate_block(
                te, yte, {"model": p_te, "baseline_rule": rule_proba(te, k), "logistic_regression": p_te_lr},
                k, labels, thr, args.bootstrap)
            if k == 2:
                run["calibration"]["diagnostic_holdout"] = {
                    "raw": calib_metrics(yte, p_te[:, 1]),
                    "calibrated": calib_metrics(yte, apply_calibration(calibrator, p_te[:, 1])),
                    "note": "calibrator fitted on validation predictions of the early-fit model, applied to the refit model"}
            confidence = None
            if k == 2:
                # conformal thresholds from VALIDATION only; the holdout is used to check them, never to set them
                act_va, act_te = (va["releases_12m"] >= 1).to_numpy(), (te["releases_12m"] >= 1).to_numpy()
                p_va_cal = apply_calibration(calibrator, p_val_model[:, 1])
                p_te_cal = apply_calibration(calibrator, p_te[:, 1])
                confidence = fit_conformal(yva, p_va_cal, act_va)
                confidence["holdout_check"] = check_coverage(confidence, yte, p_te_cal, act_te)
                confidence["holdout_check"]["note"] = ("thresholds fitted on the early-fit model's validation predictions and "
                                                       "applied to the refit model; coverage is NOT guaranteed under shift")
                run["confidence"] = confidence
                run["diagnostic_holdout_ranking"] = {"all": ranking_report(yte, p_te[:, 1]),
                                                     "active_at_T": ranking_report(yte[act_te], p_te[act_te, 1]),
                                                     "rule_active_at_T": ranking_report(yte[act_te], rule_proba(te, 2)[act_te, 1])}
                run["validation_ranking"] = {"all": ranking_report(yva, p_val_model[:, 1]),
                                             "active_at_T": ranking_report(yva[act_va], p_val_model[act_va, 1])}
            run["diagnostic_holdout"]["role"] = ("DIAGNOSTIC: this period was inspected in earlier experiments; "
                                                 "not evidence of future performance")
            # ---- cohorts on the diagnostic holdout
            cohorts = {
                "active_at_T (>=1 release in prior 12m)": (te["releases_12m"] >= 1).to_numpy(),
                "inactive_at_T": (te["releases_12m"] < 1).to_numpy(),
                "github_features_present": te["commits_12m"].notna().to_numpy(),
                "github_features_absent": te["commits_12m"].isna().to_numpy(),
                "repository_seen_in_training": te["repository"].isin(train_repos).to_numpy(),
                "repository_unseen_or_unknown": (~te["repository"].isin(train_repos)).to_numpy(),
                "age_over_3y": (te["age_days"] > 1095).to_numpy(),
                "age_up_to_3y": (te["age_days"] <= 1095).to_numpy(),
            }
            run["diagnostic_holdout_cohorts"] = {}
            for cname, mask in cohorts.items():
                if mask.sum() < 50 or len(set(yte[mask])) < 2:
                    run["diagnostic_holdout_cohorts"][cname] = {"rows": int(mask.sum()), "note": "too small / one class"}
                    continue
                sub = te[mask].reset_index(drop=True)
                run["diagnostic_holdout_cohorts"][cname] = evaluate_block(
                    sub, yte[mask], {"model": p_te[mask], "baseline_rule": rule_proba(sub, k)}, k, labels, thr,
                    min(args.bootstrap, 300))
            # ---- save serving candidate (not wired into the API)
            tag = f"{target}_{profile}"
            final.get_booster().save_model(str(args.models_dir / f"maintenance_{tag}.json"))
            meta = {
                "ecosystem": info.get('ecosystem', 'npm'),
                "model_version": f"xgb-{info.get('ecosystem', 'npm')}-{info['collected_at']}-{LABEL_POLICY_VERSION}-{tag}",
                "trained_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "label_policy_version": LABEL_POLICY_VERSION, "target": target, "labels": labels,
                "profile": profile, "features": features, "feature_labels": {f: FEATURE_LABELS[f] for f in features},
                "decision_threshold": threshold, "calibration": calibrator, "confidence": confidence, "best_params": params,
                "trained_on_periods": ["early", "train(validation)"],
                "validation_macro_f1": run["validation"]["models"]["model"]["macro_f1"],
                "diagnostic_holdout_macro_f1": run["diagnostic_holdout"]["models"]["model"]["macro_f1"],
                "evaluation_status": "diagnostic_holdout_not_pristine; confirm on a new future outcome window",
                "versions": {"xgboost": xgb.__version__, "scikit-learn": sklearn.__version__},
                "dataset": {"collected_at": info["collected_at"], "input_sha256": info["input_sha256"]},
            }
            (args.models_dir / f"metadata_{tag}.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
            results["runs"][tag] = run
            print(f"{tag}: validation macro-F1 {meta['validation_macro_f1']:.3f} | "
                  f"diagnostic holdout macro-F1 {meta['diagnostic_holdout_macro_f1']:.3f}", flush=True)
    results["elapsed_seconds"] = round(time.time() - started, 1)
    (args.reports_dir / "metrics_v2.json").write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    write_markdown(results, args.reports_dir / "EVALUATION_V2.md")
    print(f"done in {results['elapsed_seconds']}s -> {args.reports_dir}")


def write_markdown(results, path: Path):
    def row(name, m, ci=None):
        c = f"[{ci[0]:.3f}; {ci[1]:.3f}]" if ci else ""
        extra = f"{m.get('pr_auc', float('nan')):.3f}" if "pr_auc" in m else "-"
        return (f"| {name} | {m['macro_f1']:.3f} | {c} | {m['balanced_accuracy']:.3f} | {m['accuracy']:.3f} | {extra} |")
    lines = [f"# Evaluation, label policy `{results['label_policy_version']}`", "",
             "*Generated by `training/train_v2.py`. Do not edit by hand.*", "",
             "**Reading guide.** *Validation* is the model-selection period and is never a test result. "
             "*Diagnostic holdout* was inspected in earlier experiments, so it shows behaviour on a later period "
             "but is not proof of future performance. Confidence intervals resample whole repositories.", "",
             "## Dataset", "", "```json", json.dumps(results["dataset"]["splits"], indent=1), "```", ""]
    for tag, run in results["runs"].items():
        lines += [f"## {tag}", "", f"Selection rule: {run['selection_rule']}; selected candidate #{run['selected_candidate_index']}."
                  + (f" Threshold chosen on validation: {run['decision_threshold_chosen_on_validation']}."
                     if run["decision_threshold_chosen_on_validation"] is not None else ""), ""]
        for section in ("validation", "diagnostic_holdout"):
            block = run[section]
            ci = block.get("cluster_bootstrap_95ci_macro_f1", {})
            lines += [f"### {section.replace('_', ' ')} ({block['rows']} rows)", "",
                      "| Model | Macro-F1 | 95% CI (repo-cluster) | Balanced acc. | Accuracy | PR-AUC |", "|---|---|---|---|---|---|"]
            for name, m in block["models"].items():
                lines.append(row(name, m, ci.get(name)))
            lines.append("")
        if "calibration" in run:
            c = run["calibration"]
            lines += [f"Calibration (selected on validation by repo-grouped CV log-loss: **{c['selected']}**). "
                      "Diagnostic holdout, raw vs calibrated: "
                      + "; ".join(f"{n}: log-loss {v['log_loss']:.3f}, Brier {v['brier']:.3f}, ECE {v['ece_10_equal_count_bins']:.3f}"
                                  for n, v in c["diagnostic_holdout"].items() if isinstance(v, dict)), ""]
        if "confidence" in run:
            cf = run["confidence"]; hc = cf["holdout_check"]
            lines += [f"Confidence (split conformal, target coverage {cf['target_coverage']:.0%}, fitted on validation). "
                      "Check on the diagnostic holdout:", "",
                      "| Group | Rows | Coverage | Confident | Accuracy when confident |", "|---|---|---|---|---|"]
            for g in ("all", "active_at_T", "inactive_at_T", "true_stop", "true_continue"):
                b = hc[g]
                if b.get("rows"):
                    acc = "-" if b["accuracy_when_confident"] is None else f"{b['accuracy_when_confident']:.3f}"
                    lines.append(f"| {g} | {b['rows']} | {b['coverage']:.3f} | {b['share_confident']:.3f} | {acc} |")
            lines.append("")
        if "diagnostic_holdout_ranking" in run:
            rk = run["diagnostic_holdout_ranking"]
            lines += ["Ranking on the diagnostic holdout (precision among the highest-scored packages; lift = precision / base stop rate):", "",
                      "| Group | Base rate | Top 5% | Top 10% | Top 20% | Brier skill |", "|---|---|---|---|---|---|"]
            for g, r in rk.items():
                t = r["top"]
                sk = r["brier_skill_vs_base_rate"]
                lines.append(f"| {g} | {r['base_stop_rate']:.3f} | " + " | ".join(
                    f"{t[x]['precision']:.3f} (x{t[x]['lift']:.2f})" if t[x]["lift"] else f"{t[x]['precision']:.3f}" for x in ("5%", "10%", "20%"))
                    + f" | {'-' if sk is None else f'{sk:.3f}'} |")
            lines.append("")
        lines += ["Per-class (diagnostic holdout, model): "
                  + "; ".join(f"{c}: P {v['precision']:.3f} R {v['recall']:.3f} F1 {v['f1']:.3f} n={v['support']}"
                              for c, v in run["diagnostic_holdout"]["models"]["model"]["per_class"].items()), ""]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
