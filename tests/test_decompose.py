"""Hand-worked checks of the contribution formulas in app/tools/decompose.py.

Every expected number here is worked out by hand in the comments, not by the code under
test.
"""

from __future__ import annotations

import pytest

from app.tools import decompose
from app.tools.query import Cell


def _by_segment(contributions):
    return {c.segment: c for c in contributions}


def test_additive_contribution_is_segment_change():
    a = {"x": Cell(100, None), "y": Cell(50, None)}
    b = {"x": Cell(70, None), "y": Cell(60, None), "z": Cell(5, None)}
    got = _by_segment(decompose.additive(a, b))
    assert got["x"].contribution == -30
    assert got["y"].contribution == 10
    assert got["z"].contribution == 5  # new segment: 5 - 0
    assert sum(c.contribution for c in got.values()) == (135 - 150)


def test_rate_mix_hand_worked_example():
    # Month a: X has 2/10 late, Y has 6/30 late -> overall 8/40 = 0.20 (R0).
    # Month b: X has 6/20 late, Y has 3/20 late -> overall 9/40 = 0.225. Change = 0.025.
    a = {"X": Cell(2, 10), "Y": Cell(6, 30)}
    b = {"X": Cell(6, 20), "Y": Cell(3, 20)}
    got = _by_segment(decompose.rate_mix(a, b, Cell(8, 40), Cell(9, 40)))
    x, y = got["X"], got["Y"]
    # X: w0=0.25, w1=0.5, r0=0.2, r1=0.3
    #   rate = 0.1*0.25 = 0.025; mix = 0.25*(0.2-0.2) = 0; inter = 0.25*0.1 = 0.025
    assert x.rate_effect == pytest.approx(0.025)
    assert x.mix_effect == pytest.approx(0.0)
    assert x.interaction_effect == pytest.approx(0.025)
    assert x.contribution == pytest.approx(0.05)
    # Y: w0=0.75, w1=0.5, r0=0.2, r1=0.15
    #   rate = -0.05*0.75 = -0.0375; mix = -0.25*0 = 0; inter = -0.25*-0.05 = 0.0125
    assert y.rate_effect == pytest.approx(-0.0375)
    assert y.interaction_effect == pytest.approx(0.0125)
    assert y.contribution == pytest.approx(-0.025)
    # 0.05 + (-0.025) = 0.025 = 0.225 - 0.20
    assert x.contribution + y.contribution == pytest.approx(0.025)


def test_rate_mix_needs_interaction_to_add_up():
    a = {"X": Cell(2, 10), "Y": Cell(6, 30)}
    b = {"X": Cell(6, 20), "Y": Cell(3, 20)}
    parts = decompose.rate_mix(a, b, Cell(8, 40), Cell(9, 40))
    without_interaction = sum(c.rate_effect + c.mix_effect for c in parts)
    assert without_interaction == pytest.approx(0.025 - 0.0375)  # short by 0.0375
    assert without_interaction != pytest.approx(0.025)


def test_rate_mix_mix_effect_when_rates_differ():
    # Month a: X 1/10 (0.1), Y 9/30 (0.3) -> R0 = 10/40 = 0.25.
    # Month b: same rates, weights flip: X 3/30, Y 3/10 -> R1 = 6/40 = 0.15. Change -0.10.
    a = {"X": Cell(1, 10), "Y": Cell(9, 30)}
    b = {"X": Cell(3, 30), "Y": Cell(3, 10)}
    got = _by_segment(decompose.rate_mix(a, b, Cell(10, 40), Cell(6, 40)))
    # X: rate 0; mix = (0.75-0.25)*(0.1-0.25) = -0.075; inter 0
    assert got["X"].rate_effect == pytest.approx(0.0)
    assert got["X"].mix_effect == pytest.approx(-0.075)
    # Y: rate 0; mix = (0.25-0.75)*(0.3-0.25) = -0.025
    assert got["Y"].mix_effect == pytest.approx(-0.025)
    assert sum(c.contribution for c in got.values()) == pytest.approx(-0.10)


def test_rate_mix_new_and_gone_segments_are_pure_mix():
    # Month a: X 2/10, Y 2/10 -> R0 = 0.2.  Month b: X 2/10, Z 8/10 -> R1 = 0.5.
    a = {"X": Cell(2, 10), "Y": Cell(2, 10)}
    b = {"X": Cell(2, 10), "Z": Cell(8, 10)}
    got = _by_segment(decompose.rate_mix(a, b, Cell(4, 20), Cell(10, 20)))
    # Y gone: -0.5*(0.2-0.2) = 0.   Z new: 0.5*(0.8-0.2) = 0.3.   X: 0.
    assert got["Y"].contribution == pytest.approx(0.0)
    assert got["Z"].contribution == pytest.approx(0.3)
    assert got["Z"].rate_effect == 0.0 and got["Z"].value_a is None
    assert sum(c.contribution for c in got.values()) == pytest.approx(0.3)


def test_share_contributions_sum_to_zero():
    a = {"card": Cell(60, 100), "voucher": Cell(40, 100)}
    b = {"card": Cell(30, 100), "voucher": Cell(70, 100)}
    got = _by_segment(decompose.share(a, b))
    assert got["card"].contribution == pytest.approx(-0.3)
    assert got["voucher"].contribution == pytest.approx(0.3)


def test_rank_by_absolute_contribution_then_name():
    a = {"a": Cell(0, None), "b": Cell(0, None), "c": Cell(0, None)}
    b = {"a": Cell(1, None), "b": Cell(-5, None), "c": Cell(-1, None)}
    assert [c.segment for c in decompose.rank(decompose.additive(a, b))] == ["b", "a", "c"]


def test_rate_mix_rejects_zero_overall_base():
    with pytest.raises(ValueError):
        decompose.rate_mix({}, {}, Cell(0, 0), Cell(1, 1))
