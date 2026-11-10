"""E-12b regime classifier (docs/HYPOTHESIS.md §4): every regime on a synthetic series, the hysteresis, the dwell, the
warm-up, the gaps, causality, the checkpoint, the constants pinned to §8.1, and the harness demonstration that the
label changes nothing but the ``regime`` column of ``per_bar.csv``."""

from __future__ import annotations

import csv
import filecmp
import math
from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path

import pytest

import cts.backtest.harness as harness_module
from cts.backtest.result import RESULT_FILES
from cts.backtest.splits import DEFAULT_HYPOTHESIS_PATH
from cts.core import types as core_types
from cts.core.types import Bar
from cts.features.regime import (
    DEFAULT_PARAMS,
    REGIME_CONSTANTS,
    REGIMES,
    Regime,
    RegimeDetector,
    RegimeParams,
    combine,
)
from cts.validation.hypothesis_doc import load_preregistered
from tests.decided_helpers import UNDECIDED_ID, undecided_document
from tests.harness_helpers import run_synthetic
from tests.synthetic import make_bar, random_walk_bars, shuffle_after

WARMUP = DEFAULT_PARAMS.warmup_bars


def series(
    n: int,
    *,
    drift: float,
    amplitude: float | Sequence[float],
    start_price: float = 1_000.0,
) -> list[Bar]:
    """Closes ``c_t = c_{t−1} · exp(drift ± amplitude_t)`` with the sign alternating bar by bar (zero-mean noise of a
    known standard deviation), so the trend ratio and the realised volatility are controlled exactly."""
    bars: list[Bar] = []
    price = start_price
    for i in range(n):
        a = amplitude if isinstance(amplitude, float) else amplitude[i]
        o = price
        c = o * math.exp(drift + (a if i % 2 == 0 else -a))
        bars.append(make_bar(i, o, max(o, c), min(o, c), c))
        price = c
    return bars


def labels_of(bars: Sequence[Bar], params: RegimeParams = DEFAULT_PARAMS) -> list[Regime]:
    det = RegimeDetector(params)
    return [det.update(b) for b in bars]


def amplitudes(n: int, early: float, late: float, change_at: int) -> list[float]:
    return [early if i < change_at else late for i in range(n)]


class TestContract:
    def test_enum_is_the_core_contract_with_five_regimes_plus_unknown(self) -> None:
        assert Regime is core_types.Regime
        assert {r.name for r in Regime} == {
            "BULL_HIGH_VOL",
            "BULL_LOW_VOL",
            "BEAR_HIGH_VOL",
            "BEAR_LOW_VOL",
            "SIDEWAYS",
            "UNKNOWN",
        }
        assert len(REGIMES) == 5 and Regime.UNKNOWN not in REGIMES
        assert combine("SIDEWAYS", "HIGH_VOL") is Regime.SIDEWAYS and combine("BEAR", "LOW_VOL") is Regime.BEAR_LOW_VOL

    def test_constants_equal_the_frozen_document(self) -> None:
        pre = load_preregistered(DEFAULT_HYPOTHESIS_PATH)
        documented = {k: v for k, v in pre.regime.items() if k != "gate_rule"}
        assert documented == dict(REGIME_CONSTANTS)
        assert DEFAULT_PARAMS.required_bars == 2880 == DEFAULT_PARAMS.warmup_bars

    def test_params_are_validated(self) -> None:
        with pytest.raises(ValueError, match="warmup_bars"):
            RegimeParams(warmup_bars=100)
        with pytest.raises(ValueError, match="bear_below"):
            RegimeParams(bull_above=Decimal("0.9"), bear_below=Decimal("0.95"))

    def test_refuses_out_of_order_bars(self) -> None:
        det = RegimeDetector()
        bars = random_walk_bars(3, seed=1)
        det.update(bars[1])
        with pytest.raises(ValueError, match="in order"):
            det.update(bars[0])


class TestWarmupAndRegimes:
    def test_unknown_until_the_2880th_bar(self) -> None:
        bars = series(WARMUP + 10, drift=0.001, amplitude=0.002)
        labels = labels_of(bars)
        assert set(labels[: WARMUP - 1]) == {Regime.UNKNOWN}
        assert labels[WARMUP - 1] is not Regime.UNKNOWN, "the 2,880th bar is the first labelled one"
        det = RegimeDetector()
        for b in bars[: WARMUP - 1]:
            det.update(b)
        assert det.current is Regime.UNKNOWN and det.bars_seen == WARMUP - 1
        assert det.update(bars[WARMUP - 1]) is not Regime.UNKNOWN

    @pytest.mark.parametrize(
        ("drift", "expected_trend"),
        [(0.001, "BULL"), (-0.001, "BEAR"), (0.0, "SIDEWAYS")],
    )
    def test_trend_from_the_sma_ratio(self, drift: float, expected_trend: str) -> None:
        det = RegimeDetector()
        for b in series(WARMUP, drift=drift, amplitude=0.002):
            det.update(b)
        assert det.raw_trend == expected_trend and det.trend_ratio is not None
        if expected_trend == "BULL":
            assert det.trend_ratio > DEFAULT_PARAMS.bull_above
        elif expected_trend == "BEAR":
            assert det.trend_ratio < DEFAULT_PARAMS.bear_below
        else:
            assert DEFAULT_PARAMS.bear_below <= det.trend_ratio <= DEFAULT_PARAMS.bull_above

    def test_every_regime_is_reachable(self) -> None:
        n = WARMUP
        change = n - DEFAULT_PARAMS.rv_window_bars  # the last 720 returns carry the late amplitude
        # the last 720 returns are louder (quieter) than the 2,160-value history: percentile near 1 (near 0)
        cases = {
            Regime.BULL_HIGH_VOL: series(n, drift=0.001, amplitude=amplitudes(n, 0.001, 0.004, change)),
            Regime.BULL_LOW_VOL: series(n, drift=0.001, amplitude=amplitudes(n, 0.004, 0.001, change)),
            Regime.BEAR_HIGH_VOL: series(n, drift=-0.001, amplitude=amplitudes(n, 0.001, 0.004, change)),
            Regime.BEAR_LOW_VOL: series(n, drift=-0.001, amplitude=amplitudes(n, 0.004, 0.001, change)),
            Regime.SIDEWAYS: series(n, drift=0.0, amplitude=0.002),
        }
        for expected, bars in cases.items():
            det = RegimeDetector()
            label = Regime.UNKNOWN
            for b in bars:
                label = det.update(b)
            assert label is expected, (expected, det.raw_trend, det.vol_label, det.vol_percentile)
            assert det.vol_percentile is not None and det.rv_annual is not None
            if expected in (Regime.BULL_LOW_VOL, Regime.BEAR_LOW_VOL):
                assert det.vol_percentile < 0.5
            elif expected is not Regime.SIDEWAYS:
                assert det.vol_percentile >= 0.5

    def test_realised_volatility_is_the_sample_std_of_720_log_returns(self) -> None:
        bars = series(WARMUP, drift=0.0, amplitude=0.003)
        det = RegimeDetector()
        for b in bars:
            det.update(b)
        closes = [float(b.close) for b in bars]
        rets = [math.log(closes[i] / closes[i - 1]) for i in range(len(closes) - 720, len(closes))]
        mean = sum(rets) / len(rets)
        std = math.sqrt(sum((r - mean) ** 2 for r in rets) / (len(rets) - 1))
        assert det.rv_annual == pytest.approx(std * math.sqrt(8760), rel=1e-9)

    def test_gaps_count_bars_present_and_never_reset(self) -> None:
        n = WARMUP + 51
        bars = series(n, drift=0.001, amplitude=amplitudes(n, 0.001, 0.004, n - 720 - 51))
        with_gap = bars[:100] + bars[101:]  # one missing hour: the windows count the bars present
        labels = labels_of(with_gap)
        assert labels[WARMUP - 2] is Regime.UNKNOWN and labels[WARMUP - 1] is Regime.BULL_HIGH_VOL
        assert len([x for x in labels if x is not Regime.UNKNOWN]) == 50 + 1


#: A tiny parameter set that makes the raw trend a function of one bar's jump (SMA_1 / SMA_2 ≷ bands ⇔ a jump of
#: more than +10.5 % / −9.5 %) so that the hysteresis and the dwell can be driven bar by bar; the volatility
#: percentile is 1 with a rank window of one value (HIGH_VOL throughout).
TINY = dict(sma_fast=1, sma_slow=2, rv_window_bars=2, rv_rank_window_bars=1, warmup_bars=3)


def jumps(steps: Sequence[str], *, start_price: float = 100.0) -> list[Bar]:
    """``"U"`` a +20 % bar (raw BULL), ``"D"`` a −20 % bar (raw BEAR), ``"F"`` a flat bar (raw SIDEWAYS)."""
    factor = {"U": 1.2, "D": 0.8, "F": 1.0}
    bars: list[Bar] = []
    price = start_price
    for i, s in enumerate(steps):
        o = price
        c = o * factor[s]
        bars.append(make_bar(i, o, max(o, c), min(o, c), c))
        price = c
    return bars


class TestHysteresisAndDwell:
    def test_trend_changes_only_after_two_consecutive_closes_on_the_new_side(self) -> None:
        params = RegimeParams(**TINY, hysteresis_bars=2, min_dwell_bars=1)  # type: ignore[arg-type]
        steps = "FFF" + "U" + "F" + "UU" + "F" + "DD"
        labels = labels_of(jumps(steps), params)
        # bars 0,1: warm-up; 2: SIDEWAYS; 3: one BULL close is not enough; 4: SIDEWAYS; 5: first BULL close of the
        # pair; 6: the second confirms BULL; 7: one SIDEWAYS close keeps BULL; 8: first BEAR; 9: the second confirms
        expected = [
            Regime.UNKNOWN,
            Regime.UNKNOWN,
            Regime.SIDEWAYS,
            Regime.SIDEWAYS,
            Regime.SIDEWAYS,
            Regime.SIDEWAYS,
            Regime.BULL_HIGH_VOL,
            Regime.BULL_HIGH_VOL,
            Regime.BULL_HIGH_VOL,
            Regime.BEAR_HIGH_VOL,
        ]
        assert labels == expected

    def test_a_label_is_held_for_24_bars_and_the_change_waits_for_expiry(self) -> None:
        params = RegimeParams(**TINY, hysteresis_bars=1, min_dwell_bars=24)  # type: ignore[arg-type]
        # labelled from bar 2 (SIDEWAYS); raw BULL from bar 6 on: the label may change at the 25th labelled bar
        steps = "FFFFFF" + "U" * 40
        labels = labels_of(jumps(steps), params)
        first = 2
        assert labels[first] is Regime.SIDEWAYS
        assert set(labels[first : first + 24]) == {Regime.SIDEWAYS}, "held for 24 bars"
        assert labels[first + 24] is Regime.BULL_HIGH_VOL, "applied at dwell expiry"
        assert set(labels[first + 24 :]) == {Regime.BULL_HIGH_VOL}

    def test_a_change_that_no_longer_holds_at_expiry_is_not_applied(self) -> None:
        params = RegimeParams(**TINY, hysteresis_bars=1, min_dwell_bars=24)  # type: ignore[arg-type]
        steps = "FFFFFF" + "U" * 10 + "F" * 30  # BULL called for during the dwell only
        labels = labels_of(jumps(steps), params)
        assert set(labels[2:]) == {Regime.SIDEWAYS}

    def test_a_change_after_expiry_is_applied_at_the_first_bar_that_calls_for_it(self) -> None:
        params = RegimeParams(**TINY, hysteresis_bars=1, min_dwell_bars=24)  # type: ignore[arg-type]
        steps = "F" * 40 + "U" * 5
        labels = labels_of(jumps(steps), params)
        assert set(labels[2:40]) == {Regime.SIDEWAYS} and labels[40] is Regime.BULL_HIGH_VOL
        det = RegimeDetector(params)
        for b in jumps(steps):
            det.update(b)
        assert det.held_bars == 5 and det.confirmed_trend == "BULL"


class TestCausalityAndCheckpoint:
    def test_labels_before_t_do_not_depend_on_bars_after_t(self) -> None:
        bars = random_walk_bars(WARMUP + 300, seed=3, vol=0.004)
        t = WARMUP + 150
        shuffled = shuffle_after(bars, t)
        a, b = RegimeDetector(), RegimeDetector()
        la = [a.update(x) for x in bars]
        lb = [b.update(x) for x in shuffled]
        assert la[: t + 1] == lb[: t + 1]
        assert any(x is not Regime.UNKNOWN for x in la[: t + 1])
        assert a.rv_annual != b.rv_annual, "the shuffled future did reach the detector's state after t"

    def test_state_round_trip_continues_identically(self) -> None:
        bars = random_walk_bars(WARMUP + 400, seed=5, vol=0.005)
        det = RegimeDetector()
        for b in bars[: WARMUP + 100]:
            det.update(b)
        state = det.state_dict()
        other = RegimeDetector()
        other.load_state(state)
        assert other.state_dict() == state and other.current is det.current
        rest = bars[WARMUP + 100 :]
        assert [other.update(b) for b in rest] == [det.update(b) for b in rest]
        assert other.state_dict() == det.state_dict()

    def test_load_state_validates(self) -> None:
        other = RegimeDetector()
        with pytest.raises(ValueError):
            other.load_state({"bars_seen": -1})
        with pytest.raises(ValueError):
            other.load_state({"bars_seen": 1, "last_close_time_ms": "x"})
        with pytest.raises(ValueError, match="kind"):
            other.load_state({"kind": "stub", "bars_seen": 1})


class _Stub:
    """E-12a's stub, kept here only to demonstrate what the real labels change: nothing but one column."""

    def __init__(self) -> None:
        self.bars_seen = 0

    def update(self, bar: Bar) -> Regime:
        self.bars_seen += 1
        return Regime.UNKNOWN


class TestHarnessUnchangedExceptTheLabel:
    def test_every_artifact_is_byte_identical_except_the_regime_column(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # Moved at E-60 from the default family H1 to the undecided test family: the window, long enough for the
        # classifier's warm-up, reaches the validation split, which a decided family no longer registers. The
        # subject, the byte identity of the artifacts, does not depend on the family; the bars are the same.
        # Moved at E-61: a validation read needs a frozen governing document, which the bare id ``HX`` has not; both
        # runs are handed the test family's frozen copy (the same document for both, so nothing else differs).
        bars = random_walk_bars(WARMUP + 400, seed=9, vol=0.006, volume=Decimal("5000"))
        hx = {"hypothesis_id": UNDECIDED_ID, "hypothesis_path": undecided_document(tmp_path / "hx")}
        real_bt, real = run_synthetic(tmp_path / "real", bars, trial_id="regime-real", **hx)
        assert real_bt.reads_validation()
        monkeypatch.setattr(harness_module, "RegimeDetector", _Stub)
        stub_bt, stub = run_synthetic(tmp_path / "stub", bars, trial_id="regime-real", **hx)
        assert real.fills and real.status == stub.status == "completed"
        for name in RESULT_FILES:
            if name in ("per_bar.csv", "metrics.json", "config.json"):
                continue
            assert filecmp.cmp(real_bt.out_dir / name, stub_bt.out_dir / name, shallow=False), name
        with (real_bt.out_dir / "per_bar.csv").open(encoding="utf-8", newline="") as fh:
            real_rows = list(csv.DictReader(fh))
        with (stub_bt.out_dir / "per_bar.csv").open(encoding="utf-8", newline="") as fh:
            stub_rows = list(csv.DictReader(fh))
        assert len(real_rows) == len(stub_rows)
        for a, b in zip(real_rows, stub_rows, strict=True):
            assert {k: v for k, v in a.items() if k != "regime"} == {k: v for k, v in b.items() if k != "regime"}
        assert {r["regime"] for r in stub_rows} == {"UNKNOWN"}
        assert {r["regime"] for r in real_rows} - {"UNKNOWN"}, "the real classifier labelled bars inside the window"
        assert real.equity[-1].equity_usd == stub.equity[-1].equity_usd
