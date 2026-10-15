"""Structure feature adapter (plan task E-11): signals equal the engine's events, at their own bar, causally."""

from __future__ import annotations

import dataclasses
import math
from decimal import Decimal

import pytest

from cts.core.types import Bar, StructureSignal
from cts.data.binance_vision import Dataset
from cts.data.loader import SilverStore
from cts.features.structure import (
    StructureError,
    StructureSeries,
    bars_to_frame,
    compute_structure,
    engine_config_from_params,
)
from simulator.engine import ZONE_VIOLATED, BosChochEngine, EngineConfig, SimulationResult
from tests.synthetic import DATA_DIR, fixture_bars, fixture_frame, make_bar, random_walk_bars, shuffle_after

FIXTURE_NAMES = ("simple_bos_plus", "bos_chain", "no_false_bos")
YEAR_2024 = (1_704_067_200_000, 1_735_689_599_999)  # 2024-01-01T00:00Z .. 2024-12-31T23:59:59.999Z


def _has_2024_data() -> bool:
    if not DATA_DIR.is_dir():
        return False
    store = SilverStore(DATA_DIR)
    months = store.months("BTCUSDT", Dataset.KLINES, "1h")
    return all(f"2024-{m:02d}" in months for m in range(1, 13))


needs_data = pytest.mark.skipif(
    not _has_2024_data(), reason="data/silver has no 2024 BTCUSDT 1h bars (run scripts/backfill.py)"
)


def _dec_eq(d: Decimal | None, f: float | None) -> bool:
    if d is None or f is None:
        return d is None and f is None
    return math.isclose(float(d), f, rel_tol=0.0, abs_tol=1e-9)


def _assert_series_matches_engine(series: StructureSeries, result: SimulationResult, bars: list[Bar]) -> None:
    structure = series.structure_signals
    zones = series.zone_signals
    assert len(structure) == len(result.events)
    assert len(zones) == len(result.zone_events)
    for sig, ev in zip(structure, result.events, strict=True):
        assert sig.close_time_ms == bars[ev.bar].close_time_ms
        assert sig.event == ev.type
        assert sig.leg_after == ev.leg_after
        assert _dec_eq(sig.protect_level, ev.protect_level)
        assert _dec_eq(sig.zone_level, ev.zone_level)
        assert sig.zone_is_demand == ev.zone_is_demand
        if ev.zone_bar is not None:
            zone_bar = bars[ev.zone_bar]
            assert sig.zone_level == (zone_bar.low if ev.zone_is_demand else zone_bar.high)
    for sig, z in zip(zones, result.zone_events, strict=True):
        assert sig.event == ZONE_VIOLATED
        assert sig.close_time_ms == bars[z.bar].close_time_ms
        assert sig.close_time_ms > bars[z.event_bar].close_time_ms, "a zone breaks only after its event"
        assert _dec_eq(sig.zone_level, z.zone_level)
        assert sig.zone_is_demand == z.zone_is_demand
        # leg_after of a violation is the leg in force before the bar's own events
        before = [e for e in result.events if e.bar < z.bar]
        assert sig.leg_after == (before[-1].leg_after if before else 0)
    # emission order inside a bar: zone violations first, then structure events (engine order)
    for close_time, group in series.by_close_time.items():
        kinds = [s.event == ZONE_VIOLATED for s in group]
        assert kinds == sorted(kinds, reverse=True), f"bar {close_time}: zone events must precede structure events"
        assert all(s.close_time_ms == close_time for s in group)
    assert series.final_leg == result.final_leg
    if result.events:
        assert series.structure_signals[-1].leg_after == result.final_leg
    assert _dec_eq(series.final_protect_level, result.final_protect_level)
    assert len(series.signals) == len(structure) + len(zones)
    assert series.signals == tuple(sorted(series.signals, key=lambda s: s.close_time_ms))


@pytest.mark.parametrize("name", FIXTURE_NAMES)
def test_adapter_equals_engine_on_fixtures(name: str) -> None:
    bars = fixture_bars(name)
    result = BosChochEngine(EngineConfig()).run(fixture_frame(name))
    series = compute_structure(bars)
    _assert_series_matches_engine(series, result, bars)
    if name != "no_false_bos":
        assert series.zone_signals, "fixture is expected to contain a zone violation"
        assert series.structure_signals
    else:
        assert series.signals == (), "no_false_bos holds no break by construction"


@pytest.mark.parametrize("name", FIXTURE_NAMES)
def test_adapter_truncation_invariance_on_fixtures(name: str) -> None:
    bars = fixture_bars(name)
    full = compute_structure(bars)
    for t in range(1, len(bars)):
        prefix = compute_structure(bars[:t])
        assert prefix.signals == full.truncated(bars[t - 1].close_time_ms), f"prefix of {t} bars differs"


def test_adapter_truncation_and_shuffle_future_on_random_walk() -> None:
    bars = random_walk_bars(600, seed=21)
    full = compute_structure(bars)
    assert full.structure_signals, "the random walk should produce structure events"
    for t in (50, 123, 300, 599):
        prefix = compute_structure(bars[: t + 1])
        assert prefix.signals == full.truncated(bars[t].close_time_ms)
        shuffled = compute_structure(shuffle_after(bars, t, seed=t))
        assert shuffled.truncated(bars[t].close_time_ms) == full.truncated(bars[t].close_time_ms)


def test_last_at_and_at() -> None:
    bars = fixture_bars("bos_chain")
    series = compute_structure(bars)
    seen = 0
    for b in bars:
        group = series.at(b.close_time_ms)
        last = series.last_at(b.close_time_ms)
        assert (last is None) == (group == ())
        if group:
            assert last is group[-1]
            seen += len(group)
    assert seen == len(series.signals)
    assert series.at(123) == () and series.last_at(123) is None


def test_structure_signal_is_frozen_contract() -> None:
    series = compute_structure(fixture_bars("simple_bos_plus"))
    sig = series.structure_signals[0]
    assert isinstance(sig, StructureSignal)
    with pytest.raises(dataclasses.FrozenInstanceError):
        sig.event = "BOS-"  # type: ignore[misc]


def test_engine_config_from_params() -> None:
    cfg = engine_config_from_params({"left_bars": 2, "right_bars": 4, "min_bars": 3, "max_swings": 200, "x": 1})
    assert (cfg.left_bars, cfg.right_bars, cfg.min_bars, cfg.max_swings) == (2, 4, 3, 200)
    assert engine_config_from_params({}) == EngineConfig()
    with pytest.raises(StructureError):
        engine_config_from_params({"left_bars": 0})
    with pytest.raises(StructureError):
        engine_config_from_params({"min_bars": True})
    with pytest.raises(StructureError):
        engine_config_from_params({"max_swings": "200"})


def test_stream_validation() -> None:
    bars = fixture_bars("simple_bos_plus")
    with pytest.raises(StructureError, match="no bars"):
        compute_structure([])
    with pytest.raises(StructureError, match="mixed symbols"):
        compute_structure([bars[0], make_bar(1, 1, 2, 0.5, 1.5, symbol="ETHUSDT")])
    with pytest.raises(StructureError, match="not strictly ordered"):
        compute_structure([bars[1], bars[0]])
    bad = Bar(  # high < low: only representable with the invalid_ohlc flag; the engine refuses it
        open_time_ms=bars[0].open_time_ms,
        close_time_ms=bars[0].close_time_ms,
        symbol=bars[0].symbol,
        open=Decimal("100"),
        high=Decimal("90"),
        low=Decimal("100"),
        close=Decimal("95"),
        volume=Decimal("1"),
        quote_volume=Decimal("95"),
        num_trades=1,
        quality_flag="invalid_ohlc",
    )
    with pytest.raises(StructureError, match="every bar is invalid"):
        compute_structure([bad])
    # an invalid bar is skipped like a missing bar: the series equals the one on the valid bars
    with_bad = compute_structure(
        [
            *bars[:10],
            Bar(**{**_fields(bad), "open_time_ms": bars[10].open_time_ms, "close_time_ms": bars[10].close_time_ms}),
            *bars[11:],
        ]
    )
    without = compute_structure([*bars[:10], *bars[11:]])
    assert with_bad.signals == without.signals and with_bad.skipped_close_times == (bars[10].close_time_ms,)
    assert with_bad.at(bars[10].close_time_ms) == ()


def _fields(bar: Bar) -> dict[str, object]:
    return {f.name: getattr(bar, f.name) for f in dataclasses.fields(bar)}


def test_bars_to_frame_columns() -> None:
    bars = fixture_bars("simple_bos_plus")[:3]
    df = bars_to_frame(bars)
    assert list(df.columns) == ["high", "low", "close"]
    assert df["close"].tolist() == [float(b.close) for b in bars]


@needs_data
def test_adapter_equals_engine_on_real_2024_data() -> None:
    store = SilverStore(DATA_DIR)
    bars = store.bars("BTCUSDT", "1h", *YEAR_2024)
    assert len(bars) == 366 * 24
    result = BosChochEngine(EngineConfig()).run(bars_to_frame(bars))
    series = compute_structure(bars)
    _assert_series_matches_engine(series, result, bars)
    assert len(series.structure_signals) > 50, "a year of 1h bars should carry many structure events"


@needs_data
def test_adapter_truncation_invariance_on_real_2024_data() -> None:
    store = SilverStore(DATA_DIR)
    bars = store.bars("BTCUSDT", "1h", *YEAR_2024)
    full = compute_structure(bars)
    for t in (500, 2_000, 4_321, 8_000):
        prefix = compute_structure(bars[: t + 1])
        assert prefix.signals == full.truncated(bars[t].close_time_ms)
