"""Small statistics helpers (no SciPy dependency)."""

from __future__ import annotations

import math

import pandas as pd


def wilson_interval(successes: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% Wilson score interval for a proportion; well-behaved for small n and rates near 0/1."""
    if n == 0:
        return (math.nan, math.nan)
    p = successes / n
    denom = 1 + z**2 / n
    centre = (p + z**2 / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z**2 / (4 * n**2)) / denom
    return (max(0.0, centre - half), min(1.0, centre + half))


def chi_square_independence(table: pd.DataFrame) -> tuple[float, int, float]:
    """Pearson chi-square test on a contingency table (rows = groups, cols = outcomes).

    Returns (statistic, degrees of freedom, p-value). The p-value uses the closed form of the
    chi-square survival function for even degrees of freedom, which covers the 3-group x
    2-outcome tables used here (df = 2).
    """
    observed = table.to_numpy(dtype=float)
    total = observed.sum()
    expected = observed.sum(axis=1, keepdims=True) * observed.sum(axis=0, keepdims=True) / total
    stat = float(((observed - expected) ** 2 / expected).sum())
    df = (observed.shape[0] - 1) * (observed.shape[1] - 1)
    return stat, df, chi2_sf_even_df(stat, df)


def chi2_sf_even_df(x: float, df: int) -> float:
    """P(X > x) for X ~ chi-square with even df: exp(-x/2) * sum_{i<df/2} (x/2)^i / i!."""
    if df % 2:
        raise ValueError("closed form only for even degrees of freedom")
    half = x / 2
    return math.exp(-half) * sum(half**i / math.factorial(i) for i in range(df // 2))
