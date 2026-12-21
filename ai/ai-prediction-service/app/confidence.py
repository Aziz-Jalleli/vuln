"""Prediction confidence for the binary release-stop model: split conformal prediction.

A *prediction set* is the set of outcomes that cannot be ruled out. With target coverage 1 - alpha (default 90%),
the set contains the true outcome about 90% of the time if the future resembles the calibration period.

  {"stop"} or {"continue"}   -> the model is *confident*
  both, or neither           -> the model is *uncertain*: it cannot separate the two outcomes at this level

Nonconformity score = 1 - (calibrated probability of the true class). Calibration is Mondrian: separate thresholds for
packages active / inactive at as_of, because the model behaves very differently on the two groups.

Nothing here is a guarantee under distribution shift. training/train_v2.py measures the real coverage on the later
diagnostic holdout and stores it next to the thresholds (see `holdout_check`).
"""
from __future__ import annotations

import numpy as np

CLASSES = ("continue", "stop")
DEFAULT_ALPHA = 0.10
MIN_COHORT_ROWS = 50


def _quantile(scores: np.ndarray, alpha: float) -> float:
    n = len(scores)
    level = min(1.0, np.ceil((n + 1) * (1 - alpha)) / n)
    return float(np.quantile(scores, level, method="higher"))


def _scores(y: np.ndarray, p_stop: np.ndarray) -> np.ndarray:
    return np.where(y == 1, 1.0 - p_stop, p_stop)


def fit_conformal(y, p_stop, active, alpha: float = DEFAULT_ALPHA) -> dict:
    y, p_stop, active = np.asarray(y, int), np.asarray(p_stop, float), np.asarray(active, bool)
    s = _scores(y, p_stop)
    pooled = _quantile(s, alpha)
    qhat, n = {}, {}
    for name, mask in (("active", active), ("inactive", ~active)):
        n[name] = int(mask.sum())
        qhat[name] = _quantile(s[mask], alpha) if mask.sum() >= MIN_COHORT_ROWS else pooled
    return {"method": "split conformal, Mondrian by activity at as_of; score = 1 - probability of the true class",
            "alpha": alpha, "target_coverage": round(1 - alpha, 4), "qhat": qhat, "pooled_qhat": pooled,
            "n_calibration": n, "calibrated_on": "validation period, early-fit model"}


def prediction_set(conf: dict, p_stop: float, active: bool) -> list[str]:
    q = conf["qhat"]["active" if active else "inactive"]
    out = []
    if p_stop <= q:            # score of "continue" = 1 - (1 - p_stop) = p_stop
        out.append("continue")
    if 1.0 - p_stop <= q:      # score of "stop"
        out.append("stop")
    return out


def decision_confidence(pred_set: list[str]) -> str:
    return "confident" if len(pred_set) == 1 else "uncertain"


def check_coverage(conf: dict, y, p_stop, active) -> dict:
    """Empirical behaviour on a later period: coverage, how often the model is confident, accuracy when confident."""
    y, p_stop, active = np.asarray(y, int), np.asarray(p_stop, float), np.asarray(active, bool)
    sets = [prediction_set(conf, float(p), bool(a)) for p, a in zip(p_stop, active)]
    covered = np.array([CLASSES[int(t)] in s for t, s in zip(y, sets)])
    single = np.array([len(s) == 1 for s in sets])
    right = np.array([len(s) == 1 and s[0] == CLASSES[int(t)] for t, s in zip(y, sets)])

    def block(mask):
        m = int(mask.sum())
        if m == 0:
            return {"rows": 0}
        sm = mask & single
        return {"rows": m, "coverage": float(covered[mask].mean()),
                "share_confident": float(sm.sum() / m),
                "accuracy_when_confident": float(right[sm].sum() / sm.sum()) if sm.sum() else None,
                "share_both_outcomes_possible": float(np.mean([len(s) == 2 for s, k in zip(sets, mask) if k])),
                "share_empty_set": float(np.mean([len(s) == 0 for s, k in zip(sets, mask) if k]))}
    return {"target_coverage": conf["target_coverage"], "all": block(np.ones(len(y), bool)),
            "active_at_T": block(active), "inactive_at_T": block(~active),
            "true_stop": block(y == 1), "true_continue": block(y == 0)}
