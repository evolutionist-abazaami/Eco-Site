"""Analytic Hierarchy Process (Saaty, 1980).

Weights are the normalised principal right eigenvector of the pairwise matrix
(default) or the row geometric mean approximation. Consistency:
``CI = (lambda_max - n) / (n - 1)`` and ``CR = CI / RI``.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import asdict, dataclass
from typing import Literal

import numpy as np

Method = Literal["eigenvector", "geometric_mean"]

# Random Index: Saaty, T.L. (1980), The Analytic Hierarchy Process, McGraw-Hill.
RANDOM_INDEX = {
    1: 0.0, 2: 0.0, 3: 0.58, 4: 0.90, 5: 1.12, 6: 1.24, 7: 1.32, 8: 1.41,
    9: 1.45, 10: 1.49, 11: 1.51, 12: 1.48, 13: 1.56, 14: 1.57, 15: 1.59,
}
CR_THRESHOLD = 0.10
SAATY_VALUES = tuple([1 / k for k in range(9, 1, -1)] + [float(k) for k in range(1, 10)])


class AHPError(ValueError):
    """The pairwise comparisons cannot be used."""


@dataclass(frozen=True)
class AHPResult:
    n: int
    method: str
    matrix: list[list[float]]
    normalised_matrix: list[list[float]]
    weights: list[float]
    lambda_max: float
    consistency_index: float
    random_index: float
    consistency_ratio: float
    is_consistent: bool

    def to_dict(self) -> dict:
        return asdict(self)


def snap_to_saaty(value: float) -> float:
    """Return the exact scale value for a rounded input such as 0.333."""
    if not np.isfinite(value) or value <= 0:
        raise AHPError(f"{value} is not a positive Saaty scale value.")
    best = min(SAATY_VALUES, key=lambda s: abs(s - value))
    if abs(best - value) > 0.005:
        raise AHPError(f"{value} is not on the Saaty scale (1-9 and reciprocals).")
    return best


def build_matrix(n: int, upper: Sequence[float]) -> np.ndarray:
    """Build a reciprocal matrix from the row-major upper triangle."""
    if not 1 <= n <= max(RANDOM_INDEX):
        raise AHPError(f"AHP supports 1 to {max(RANDOM_INDEX)} criteria, got {n}.")
    expected = n * (n - 1) // 2
    if len(upper) != expected:
        raise AHPError(f"{n} criteria need {expected} comparisons, got {len(upper)}.")
    matrix = np.ones((n, n))
    for (i, j), raw in zip(zip(*np.triu_indices(n, 1)), upper):
        value = snap_to_saaty(raw)
        matrix[i, j], matrix[j, i] = value, 1 / value
    return matrix


def validate_matrix(matrix: Sequence[Sequence[float]]) -> np.ndarray:
    """Check shape, diagonal and reciprocity, returning an exact matrix."""
    try:
        a = np.asarray(matrix, dtype=float)
    except (TypeError, ValueError) as exc:
        raise AHPError("The matrix must be rectangular and numeric.") from exc
    if a.ndim != 2 or a.shape[0] != a.shape[1] or a.shape[0] == 0:
        raise AHPError("The comparison matrix must be square.")
    if not np.allclose(np.diag(a), 1):
        raise AHPError("Diagonal values must equal 1.")
    n = a.shape[0]
    exact = build_matrix(n, [a[i, j] for i, j in zip(*np.triu_indices(n, 1))])
    if not np.allclose(a, exact, atol=0.006):
        raise AHPError("The matrix is not reciprocal: a[j][i] must equal 1 / a[i][j].")
    return exact


def calculate(matrix: Sequence[Sequence[float]], method: Method = "eigenvector") -> AHPResult:
    a = validate_matrix(matrix)
    n = a.shape[0]
    if method == "eigenvector":
        values, vectors = np.linalg.eig(a)
        k = int(np.argmax(values.real))
        lambda_max = float(values[k].real)
        weights = np.abs(vectors[:, k].real)
        weights = weights / weights.sum()
    elif method == "geometric_mean":
        weights = np.exp(np.log(a).mean(axis=1))
        weights = weights / weights.sum()
        lambda_max = float(((a @ weights) / weights).mean())
    else:
        raise AHPError(f"Unknown method '{method}'.")

    ri = RANDOM_INDEX[n]
    # One or two criteria are always perfectly consistent; RI = 0 makes CI/RI undefined.
    ci = max(0.0, (lambda_max - n) / (n - 1)) if n > 2 else 0.0
    cr = ci / ri if n > 2 else 0.0
    return AHPResult(
        n=n, method=method, matrix=a.tolist(),
        normalised_matrix=(a / a.sum(axis=0)).tolist(), weights=weights.tolist(),
        lambda_max=lambda_max if n > 2 else float(n), consistency_index=ci,
        random_index=ri, consistency_ratio=cr, is_consistent=cr < CR_THRESHOLD,
    )
