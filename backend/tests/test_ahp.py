import numpy as np
import pytest

from app.engine import ahp

# Saaty's standard 3x3 teaching example; reference values solved independently
# from the characteristic polynomial below.
M3 = [[1, 3, 5], [1 / 3, 1, 3], [1 / 5, 1 / 3, 1]]


def test_build_matrix_is_reciprocal():
    m = ahp.build_matrix(4, [3, 5, 7, 2, 4, 1 / 2])
    assert np.allclose(np.diag(m), 1)
    assert np.allclose(m * m.T, 1)
    assert m[0, 3] == 7 and m[3, 2] == 2


def test_known_example():
    r = ahp.calculate(M3)
    # For a 3x3 reciprocal matrix, lambda_max = 1 + t + 1/t with t = (a13/(a12*a23))^(1/3).
    t = (5 / 9) ** (1 / 3)
    assert r.lambda_max == pytest.approx(1 + t + 1 / t, abs=1e-9)
    assert r.weights == pytest.approx([0.6370, 0.2583, 0.1047], abs=1e-4)
    assert r.consistency_index == pytest.approx((r.lambda_max - 3) / 2)
    assert r.consistency_ratio == pytest.approx(0.0332, abs=1e-3)
    assert r.is_consistent


def test_methods_agree_for_three_criteria():
    # The geometric mean equals the eigenvector exactly when n = 3.
    a, b = ahp.calculate(M3), ahp.calculate(M3, "geometric_mean")
    assert a.weights == pytest.approx(b.weights, abs=1e-9)


def test_recovers_weights_of_consistent_matrix():
    m = [[1, 2, 4, 8], [1 / 2, 1, 2, 4], [1 / 4, 1 / 2, 1, 2], [1 / 8, 1 / 4, 1 / 2, 1]]
    r = ahp.calculate(m)
    assert r.weights == pytest.approx([8 / 15, 4 / 15, 2 / 15, 1 / 15])
    assert r.consistency_ratio == pytest.approx(0, abs=1e-9)


def test_normalisation():
    r = ahp.calculate(M3)
    assert np.allclose(np.sum(r.normalised_matrix, axis=0), 1)
    assert sum(r.weights) == pytest.approx(1)


def test_inconsistent_matrix_is_flagged():
    r = ahp.calculate([[1, 9, 1 / 9], [1 / 9, 1, 9], [9, 1 / 9, 1]])
    assert r.consistency_ratio > 0.1 and not r.is_consistent


@pytest.mark.parametrize("m,w", [([[1]], [1]), ([[1, 4], [1 / 4, 1]], [0.8, 0.2])])
def test_small_matrices(m, w):
    r = ahp.calculate(m)
    assert r.weights == pytest.approx(w) and r.consistency_ratio == 0 and r.is_consistent


def test_rounded_reciprocals_are_snapped():
    assert ahp.calculate([[1, 3], [0.333, 1]]).matrix[1][0] == 1 / 3


@pytest.mark.parametrize("m", [
    [[1, 3], [3, 1]], [[2, 3], [1 / 3, 1]], [[1, 10], [0.1, 1]], [[1, 2, 3], [0.5, 1, 1]],
    [[1, 0], [0, 1]], [[1, 2], [0.5]], [],
])
def test_invalid_matrices_are_rejected(m):
    with pytest.raises(ahp.AHPError):
        ahp.calculate(m)
