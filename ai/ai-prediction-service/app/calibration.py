"""Probability calibration shared by training (fit) and serving (apply). Pure numpy, no pickles."""
from __future__ import annotations

import numpy as np


def _logit(p):
    p = np.clip(np.asarray(p, dtype=float), 1e-6, 1 - 1e-6)
    return np.log(p / (1 - p))


def apply_calibration(cal: dict | None, p) -> np.ndarray:
    """Map raw P(class 1) to calibrated probabilities. `cal` is the dict stored in model metadata."""
    p = np.asarray(p, dtype=float)
    if not cal or cal.get("method", "raw") == "raw":
        return p
    if cal["method"] == "platt":
        z = cal["coef"] * _logit(p) + cal["intercept"]
        return 1.0 / (1.0 + np.exp(-z))
    if cal["method"] == "isotonic":
        return np.interp(p, cal["x"], cal["y"])
    raise ValueError(f"unknown calibration method {cal['method']!r}")
