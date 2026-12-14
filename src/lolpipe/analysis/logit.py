"""Logistic regression by iteratively reweighted least squares (numpy only).

Small and dependency-free on purpose: the models here have ~10 coefficients and a few thousand
rows. Returns coefficients with Wald standard errors and 95% intervals, reported as odds ratios.
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def fit_logit(X: pd.DataFrame, y: pd.Series, max_iter: int = 50, tol: float = 1e-8) -> pd.DataFrame:
    """Fit P(y=1) = sigmoid(intercept + X @ beta). X must not include an intercept column."""
    design = np.column_stack([np.ones(len(X)), X.to_numpy(dtype=float)])
    target = y.to_numpy(dtype=float)
    beta = np.zeros(design.shape[1])
    for _ in range(max_iter):
        p = 1 / (1 + np.exp(-design @ beta))
        w = p * (1 - p)
        hessian = design.T @ (design * w[:, None])
        step = np.linalg.solve(hessian, design.T @ (target - p))
        beta += step
        if np.max(np.abs(step)) < tol:
            break
    p = 1 / (1 + np.exp(-design @ beta))
    cov = np.linalg.inv(design.T @ (design * (p * (1 - p))[:, None]))
    se = np.sqrt(np.diag(cov))
    names = ["intercept", *X.columns]
    out = pd.DataFrame({"term": names, "coef": beta, "se": se})
    out["z"] = out.coef / out.se
    out["odds_ratio"] = np.exp(out.coef)
    out["or_low"] = np.exp(out.coef - 1.96 * out.se)
    out["or_high"] = np.exp(out.coef + 1.96 * out.se)
    return out


def log_likelihood(X: pd.DataFrame, y: pd.Series, fit: pd.DataFrame) -> float:
    design = np.column_stack([np.ones(len(X)), X.to_numpy(dtype=float)])
    p = 1 / (1 + np.exp(-design @ fit.coef.to_numpy()))
    p = np.clip(p, 1e-12, 1 - 1e-12)
    t = y.to_numpy(dtype=float)
    return float(np.sum(t * np.log(p) + (1 - t) * np.log(1 - p)))
