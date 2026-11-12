"""E-71: the per-coin overlays of ``docs/e71/addendum_1_phase3_candidates.md`` (``cts/strategies/overlays.py``).

Each rule is checked on hand-built bars against the number the addendum's sentence gives, then for causality (a
signal does not change when the bars after it are cut off or replaced), then inside the symbol-set harness: an
overlay that never binds leaves every fill of its base as it was, and one that binds changes exactly the size or the
exit it is meant to change. Synthetic bars only.
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from cts.backtest.dataset import MarketDataSet
from cts.core.time import MS_PER_DAY
from cts.core.types import ZERO, Bar, Direction, Position, Regime, Signal
from cts.execution.sim import SimConfig
from cts.features.regime import RegimeDetector
from cts.portfolio.allocator import Allocator
from cts.strategies import overlays
from cts.strategies.base import BaseStrategy, StrategyError
from cts.strategies.catalog import build_strategy, load_strategy
from cts.strategies.overlays import Lagged, LossBrake, LossLimit, RegimeGate, VolScaled, build_overlay
from tests.harness_helpers import ScriptedStrategy
from tests.portfolio_helpers import market_of
from tests.synthetic import START_MS, make_bar, random_walk_bars, shuffle_after
from tests.test_lookahead import _prefix
from tests.test_portfolio_harness import run_set

SYMBOL = "BTCUSDT"
BULL = Regime.BULL_LOW_VOL
DEEP = Decimal("50000")


def _flat() -> Position:
    return Position.flat(SYMBOL)


def _held(quantity: str, entry: str) -> Position:
    return Position(SYMBOL, Decimal(quantity), Decimal(entry), ZERO, ZERO, ZERO, 0)


def _closes(*closes: float) -> list[Bar]:
    return [make_bar(i, c, c * 1.001, c * 0.999, c) for i, c in enumerate(closes)]


def _scripted(script: dict[int, Direction]) -> ScriptedStrategy:
    return ScriptedStrategy(SYMBOL, script)


def _answers(strategy: BaseStrategy, bars: list[Bar], regime: Regime = BULL) -> list[tuple[str, float]]:
    out: list[tuple[str, float]] = []
    for bar in bars:
        signal = strategy.on_bar(bar, None, regime, _flat())
        assert signal is not None
        out.append((signal.target_direction, signal.strength))
    return out


# --------------------------------------------------------------------------------------
# the common mechanics
# --------------------------------------------------------------------------------------


def test_an_overlay_asks_its_base_and_answers_under_its_own_name() -> None:
    base = _scripted({0: "long", 2: "short", 4: "flat"})
    gate = RegimeGate(base)
    bars = _closes(100, 101, 102, 103, 104)
    assert _answers(gate, bars) == [("long", 1.0), ("long", 1.0), ("short", 1.0), ("short", 1.0), ("flat", 1.0)]
    assert gate.strategy_id == "scripted/default+regime_gate" and gate.symbol == SYMBOL
    assert gate.bars_seen == base.bars_seen == 5
    state = gate.state_dict()
    assert state["strategy_id"] == gate.strategy_id and state["base"] == base.state_dict()
    with pytest.raises(StrategyError, match="in order"):
        gate.on_bar(bars[0], None, BULL, _flat())  # the base's own checks apply


def test_the_name_carries_the_parameter_and_an_overlay_wraps_no_overlay() -> None:
    base = _scripted({0: "long"})
    assert build_overlay("vol_scaled", base, {"sigma_target": "0.60"}).strategy_id == "scripted/default+vol_scaled:0.60"
    assert build_overlay("loss_limit", base, {"limit": "0.10"}).strategy_id == "scripted/default+loss_limit:0.10"
    assert build_overlay("loss_brake", base, {"delta": 0.2}).strategy_id == "scripted/default+loss_brake:0.2"
    assert build_overlay("regime_gate", base, {}).strategy_id == "scripted/default+regime_gate"
    with pytest.raises(StrategyError, match="not another overlay"):
        RegimeGate(RegimeGate(base))


@pytest.mark.parametrize(
    ("name", "params", "says"),
    [
        ("vol_scaled", {}, "exactly"),
        ("vol_scaled", {"sigma_target": "0.6", "window": 10}, "exactly"),
        ("vol_scaled", {"sigma_target": "high"}, "not a number"),
        ("vol_scaled", {"sigma_target": "0"}, "positive"),
        ("vol_scaled", {"sigma_target": True}, "must be a number"),
        ("loss_limit", {"limit": "1.5"}, r"in \(0, 1\)"),
        ("loss_limit", {"limit": "-0.1"}, r"in \(0, 1\)"),
        ("loss_brake", {"delta": "0"}, "positive"),
        ("regime_gate", {"x": 1}, "exactly"),
        ("trailing_stop", {}, "unknown overlay"),
    ],
)
def test_an_overlay_takes_exactly_its_own_parameter(name: str, params: dict[str, object], says: str) -> None:
    with pytest.raises(StrategyError, match=says):
        build_overlay(name, _scripted({0: "long"}), params)


def test_the_cells_the_protocol_excludes_are_refused() -> None:
    tsm = build_strategy(load_strategy("tsm_12_1"), SYMBOL)
    with pytest.raises(StrategyError, match="family H5 in substance"):
        build_overlay("vol_scaled", tsm, {"sigma_target": "0.60"})
    hold = build_strategy(load_strategy("buy_hold"), SYMBOL)
    with pytest.raises(StrategyError, match="one trade"):
        build_overlay("loss_limit", hold, {"limit": "0.10"})
    # every other cell of the addendum builds
    for strategy, variant in (("bos_choch", "leg_following"), ("bos_choch", "bos_entry_choch_exit")):
        base = build_strategy(load_strategy(strategy, variant), SYMBOL)
        assert (
            build_overlay("loss_limit", base, {"limit": "0.10"}).strategy_id == f"{strategy}/{variant}+loss_limit:0.10"
        )
    assert build_overlay("regime_gate", hold, {}).strategy_id == "buy_hold/default+regime_gate"
    assert set(overlays.OVERLAYS) | set(overlays.CONTROLS) == set(overlays.OVERLAY_PARAMETER)


# --------------------------------------------------------------------------------------
# vol_scaled
# --------------------------------------------------------------------------------------


def test_vol_scaled_sizes_an_entry_by_the_rv30_of_the_hypothesis_document() -> None:
    bars = random_walk_bars(760, seed=4, vol=0.01, start_ms=START_MS - 40 * MS_PER_DAY)
    overlay = VolScaled(_scripted({0: "long"}), 0.60)
    reference = RegimeDetector()
    for i, bar in enumerate(bars):
        signal = overlay.on_bar(bar, None, BULL, _flat())
        reference.update(bar)
        assert signal is not None and signal.target_direction == "long"
        if i < 720:  # 720 returns need 721 closes
            assert reference.rv_annual is None and signal.strength == 1.0
        else:
            assert reference.rv_annual is not None
            assert signal.strength == round(min(1.0, 0.60 / reference.rv_annual), 4)
    assert reference.rv_annual is not None and 0.8 < reference.rv_annual < 1.1, "about 0.01 × √8760 = 0.94 a year"
    assert 0.5 < signal.strength < 0.8


def test_vol_scaled_never_sizes_above_the_unit() -> None:
    bars = random_walk_bars(730, seed=4, vol=0.002, start_ms=START_MS - 40 * MS_PER_DAY)  # about 19 % a year
    overlay = VolScaled(_scripted({0: "short"}), 0.60)
    assert {strength for _, strength in _answers(overlay, bars)} == {1.0}


# --------------------------------------------------------------------------------------
# loss_limit
# --------------------------------------------------------------------------------------


def test_loss_limit_leaves_at_the_limit_and_waits_for_a_new_signal() -> None:
    base = _scripted({0: "long", 6: "short", 8: "long"})
    overlay = LossLimit(base, Decimal("0.10"))
    bars = _closes(100, 95, 90.01, 90, 99, 120, 121, 122, 123, 124)
    long_100 = _held("10", "100")

    def ask(i: int, position: Position) -> Signal:
        signal = overlay.on_bar(bars[i], None, BULL, position)
        assert signal is not None
        return signal

    assert ask(0, _flat()).target_direction == "long"
    assert ask(1, long_100).target_direction == "long", "5 % under water"
    assert ask(2, long_100).target_direction == "long", "9.99 % under water"
    assert ask(3, long_100).target_direction == "flat", "exactly 10 %: the limit is reached"
    assert ask(4, _flat()).target_direction == "flat", "the base still says long: no re-entry"
    assert ask(5, _flat()).target_direction == "flat", "not even far above the old entry"
    assert ask(6, _flat()).target_direction == "short", "the base's target changed: it is followed again"
    assert ask(7, _held("-10", "121")).target_direction == "short"
    assert ask(8, _held("-10", "121")).target_direction == "long", "and long is open again after the change"
    assert ask(9, _held("10", "123")).target_direction == "long"


def test_loss_limit_measures_a_short_the_other_way_and_ignores_a_position_against_the_base() -> None:
    overlay = LossLimit(_scripted({0: "short", 3: "long"}), Decimal("0.10"))
    bars = _closes(100, 109, 110, 80, 80)
    short_100 = _held("-10", "100")
    targets = [
        overlay.on_bar(bars[0], None, BULL, _flat()),
        overlay.on_bar(bars[1], None, BULL, short_100),  # 9 % against the short
        overlay.on_bar(bars[2], None, BULL, short_100),  # 10 %: stopped
        overlay.on_bar(bars[3], None, BULL, _held("10", "100")),  # a long 20 % under water while the base says long…
    ]
    assert [s.target_direction for s in targets if s is not None] == ["short", "short", "flat", "flat"], (
        "…is stopped too: the base's change to long re-armed the rule and the long is 20 % under its entry"
    )
    # a position on the other side of the base's target is a reversal in progress, not a loss to stop
    other = LossLimit(_scripted({0: "long"}), Decimal("0.10"))
    signal = other.on_bar(bars[0], None, BULL, _held("-10", "50"))
    assert signal is not None and signal.target_direction == "long"


def test_a_stop_that_did_not_fill_is_asked_for_again() -> None:
    overlay = LossLimit(_scripted({0: "long"}), Decimal("0.10"))
    bars = _closes(100, 89, 89, 89)
    still_long = _held("10", "100")
    asked = [overlay.on_bar(bar, None, BULL, still_long) for bar in bars[1:]]
    assert [s.target_direction for s in asked if s is not None] == ["flat", "flat", "flat"]


# --------------------------------------------------------------------------------------
# regime_gate
# --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("regime", "strength"),
    [
        (Regime.BULL_HIGH_VOL, 1.0),
        (Regime.BULL_LOW_VOL, 1.0),
        (Regime.BEAR_HIGH_VOL, 1.0),
        (Regime.BEAR_LOW_VOL, 1.0),
        (Regime.SIDEWAYS, 0.0),
        (Regime.UNKNOWN, 0.0),
    ],
)
def test_the_gate_is_closed_in_a_sideways_or_unknown_regime(regime: Regime, strength: float) -> None:
    gate = RegimeGate(_scripted({0: "long"}))
    assert _answers(gate, _closes(100), regime) == [("long", strength)]


def test_a_closed_gate_lets_the_exit_of_a_reversal_through_and_opens_nothing() -> None:
    allocator = Allocator(Decimal(1000))
    bar = _closes(100)[0]
    long_held = _held("10", "100")

    def intents(regime: Regime, position: Position) -> list[tuple[str, bool]]:
        signal = RegimeGate(_scripted({0: "short"})).on_bar(bar, None, regime, position)
        assert signal is not None
        return [(i.side, i.reduce_only) for i in allocator.intents(signal, position, bar.close)]

    assert intents(BULL, long_held) == [("sell", True), ("sell", False)], "open gate: close, then open the short"
    assert intents(Regime.SIDEWAYS, long_held) == [("sell", True)], "closed gate: the exit alone"
    assert intents(Regime.SIDEWAYS, _flat()) == [], "closed gate, flat: nothing"
    assert intents(BULL, _flat()) == [("sell", False)], "the gate opens while the base still says short: enter then"


# --------------------------------------------------------------------------------------
# loss_brake
# --------------------------------------------------------------------------------------


def test_loss_brake_halves_and_then_stops_new_risk_as_the_base_loses() -> None:
    brake = LossBrake(_scripted({0: "long"}), 0.20)
    # the base is long throughout: its paper record is the sum of the close-to-close returns
    bars = _closes(100, 81, 80, 60, 75, 90)
    strengths = [s for _, s in _answers(brake, bars)]
    # falls from the peak (0 at the start): 0, .19, .2023…, .4523…, .2023…, .0023…
    assert strengths == [1.0, 1.0, 0.5, 0.0, 0.5, 1.0]
    assert brake.fall == pytest.approx(0.19 + 1 / 81 + 0.25 - 0.25 - 0.20)


def test_loss_brake_follows_the_base_not_the_position() -> None:
    brake = LossBrake(_scripted({0: "short", 2: "flat", 4: "long"}), 0.20)
    bars = _closes(100, 125, 150, 300, 300, 240)
    # short through bars 1 and 2 (−.25, −.20), flat through 3 and 4 (a doubling it did not hold), long through 5 (−.20)
    falls = []
    for bar in bars:
        brake.on_bar(bar, None, BULL, _flat())
        falls.append(round(brake.fall, 6))
    assert falls == [0.0, 0.25, 0.45, 0.45, 0.45, 0.65]


def test_loss_brake_releases_when_the_old_peak_leaves_the_window() -> None:
    brake = LossBrake(_scripted({0: "long"}), 0.20, window=3)
    strengths = [s for _, s in _answers(brake, _closes(100, 60, 60, 60, 60))]
    # the fall of .40 is measured from a peak that is three closes old at most
    assert strengths == [1.0, 0.0, 0.0, 1.0, 1.0]
    with pytest.raises(StrategyError, match="window"):
        LossBrake(_scripted({0: "long"}), 0.20, window=0)


# --------------------------------------------------------------------------------------
# the lag control of Phase 4
# --------------------------------------------------------------------------------------


def test_the_lag_control_repeats_its_base_a_fixed_number_of_closes_late() -> None:
    lagged = Lagged(_scripted({0: "long", 3: "short", 5: "flat"}), 2)
    answers = [target for target, _ in _answers(lagged, _closes(100, 101, 102, 103, 104, 105, 106, 107))]
    #          base:  long  long  long  short short flat  flat  flat
    assert answers == ["flat", "flat", "long", "long", "long", "short", "short", "flat"]
    built = build_overlay("lagged", _scripted({0: "long"}), {"bars": "24"})
    assert isinstance(built, Lagged) and built.bars == 24 and built.strategy_id == "scripted/default+lagged:24"
    assert "lagged" in overlays.CONTROLS and "lagged" not in overlays.OVERLAYS, "a control is never a candidate"
    for bars in ("0", "-1", "1.5"):
        with pytest.raises(StrategyError, match="lagged"):
            build_overlay("lagged", _scripted({0: "long"}), {"bars": bars})
    # a control may wrap any single-symbol strategy, tsm_12_1 included: it changes no size
    tsm = build_strategy(load_strategy("tsm_12_1"), SYMBOL)
    assert build_overlay("lagged", tsm, {"bars": "1"}).strategy_id == "tsm_12_1/long_short+lagged:1"


# --------------------------------------------------------------------------------------
# causality
# --------------------------------------------------------------------------------------


def _all(base_script: dict[int, Direction]) -> list[BaseStrategy]:
    return [
        VolScaled(_scripted(base_script), 0.60),
        LossLimit(_scripted(base_script), Decimal("0.10")),
        RegimeGate(_scripted(base_script)),
        LossBrake(_scripted(base_script), 0.20, window=200),
        Lagged(_scripted(base_script), 5),
    ]


def test_an_overlays_answer_does_not_depend_on_later_bars() -> None:
    bars = random_walk_bars(900, seed=8, vol=0.012, start_ms=START_MS - 40 * MS_PER_DAY)
    script: dict[int, Direction] = {0: "long", 300: "short", 600: "flat", 700: "long"}
    cut = 760
    future = shuffle_after(bars, cut)
    assert [b.close for b in future[: cut + 1]] == [b.close for b in bars[: cut + 1]]
    assert [b.close for b in future[cut + 1 :]] != [b.close for b in bars[cut + 1 :]]
    regimes = [Regime.SIDEWAYS if (i // 50) % 3 == 0 else BULL for i in range(len(bars))]

    def run(strategy: BaseStrategy, stream: list[Bar]) -> list[tuple[str, float]]:
        out = []
        position = _flat()
        for i, bar in enumerate(stream):
            signal = strategy.on_bar(bar, None, regimes[i], position)
            assert signal is not None
            out.append((signal.target_direction, signal.strength))
            quantity = {"long": "10", "short": "-10", "flat": "0"}[signal.target_direction]
            position = _held(quantity, str(bar.close)) if quantity != "0" else _flat()
        return out

    for whole, truncated, other in zip(_all(script), _all(script), _all(script), strict=True):
        full = run(whole, bars)
        assert run(truncated, bars[: cut + 1]) == full[: cut + 1], whole.strategy_id
        assert run(other, future)[: cut + 1] == full[: cut + 1], whole.strategy_id
        assert len({answer for answer in full}) > 1, f"{whole.strategy_id}: the fixture exercises the rule"


# --------------------------------------------------------------------------------------
# inside the symbol-set harness
# --------------------------------------------------------------------------------------


def _one_symbol_set(bars: list[Bar], start_index: int = 0) -> MarketDataSet:
    return MarketDataSet.from_market_data(
        [market_of(bars)],
        start_ms=bars[start_index].open_time_ms,
        end_ms=bars[-1].close_time_ms,
        warmup_bars=start_index,
        listed={SYMBOL: (bars[0].open_time_ms, None)},
    )


def _fills(result: object) -> list[tuple[int, str, Decimal, Decimal]]:
    return [(f.fill.fill_time_ms, f.fill.side, f.fill.price, f.fill.quantity) for f in result.fills]  # type: ignore[attr-defined]


def test_an_overlay_that_never_binds_leaves_every_fill_of_its_base(tmp_path: Path) -> None:
    bars = random_walk_bars(120, seed=6, vol=0.002, volume=DEEP)
    script: dict[int, Direction] = {0: "long", 40: "short", 80: "flat", 90: "long"}
    ds = _one_symbol_set(bars)
    _, base = run_set(tmp_path / "base", ds, strategies={SYMBOL: _scripted(script)}, strategy="flat")
    assert len(base.fills) == 5, "an entry, a reversal (two fills), an exit, an entry"
    for name, overlay in (
        ("vol", VolScaled(_scripted(script), 1e9)),
        ("limit", LossLimit(_scripted(script), Decimal("0.99"))),
        ("brake", LossBrake(_scripted(script), 1e9)),
    ):
        _, wrapped = run_set(tmp_path / name, ds, strategies={SYMBOL: overlay}, strategy="flat")
        assert _fills(wrapped) == _fills(base), name
        assert wrapped.equity[-1].equity_usd == base.equity[-1].equity_usd, name
        assert {f.strategy_id for f in wrapped.fills} == {overlay.strategy_id}


def test_vol_scaled_changes_the_size_of_an_entry_and_nothing_else(tmp_path: Path) -> None:
    bars = random_walk_bars(820, seed=4, vol=0.01, start_ms=START_MS - 40 * MS_PER_DAY, volume=DEEP)
    script: dict[int, Direction] = {780: "long"}
    ds = _one_symbol_set(bars, start_index=760)
    _, base = run_set(tmp_path / "base", ds, strategies={SYMBOL: _scripted(script)}, strategy="flat")
    overlay = VolScaled(_scripted(script), 0.60)
    _, scaled = run_set(tmp_path / "scaled", ds, strategies={SYMBOL: overlay}, strategy="flat")
    reference = RegimeDetector()
    for bar in bars[:781]:
        reference.update(bar)
    assert reference.rv_annual is not None
    strength = round(0.60 / reference.rv_annual, 4)
    assert 0.5 < strength < 0.8
    (plain,), (sized,) = base.fills, scaled.fills
    assert (sized.fill.fill_time_ms, sized.fill.price) == (plain.fill.fill_time_ms, plain.fill.price)
    assert plain.requested_notional_usd == Decimal(1000)
    assert sized.requested_notional_usd == Decimal(1000) * Decimal(repr(strength))
    assert float(sized.fill.quantity / plain.fill.quantity) == pytest.approx(strength, rel=1e-6)


def test_loss_limit_exits_at_the_open_after_the_close_that_reached_it(tmp_path: Path) -> None:
    closes = [100.0] * 5 + [97.0, 94.0, 91.0, 89.5, 88.0, 87.0] + [87.0] * 9
    bars = [make_bar(i, c, c * 1.002, c * 0.998, c, volume=DEEP) for i, c in enumerate(closes)]
    ds = _one_symbol_set(bars)
    overlay = LossLimit(_scripted({0: "long"}), Decimal("0.10"))
    # on the measuring scale of the signal-level envelope: on 2,000 USD the engine's own daily-loss limit (3 %)
    # would flatten this position at a loss of 6 %, before the overlay's 10 %
    scale = SimConfig(initial_equity_usd=Decimal(100_000))
    _, result = run_set(tmp_path, ds, strategies={SYMBOL: overlay}, strategy="flat", sim_config=scale)
    assert all(d.source == "strategy" for d in result.decisions), "the risk engine took no action of its own"
    entry, exit_ = result.fills
    assert entry.fill.side == "buy" and exit_.fill.side == "sell" and exit_.reduce_only
    # entered near 100.02; 89.5 is the first close at least 10 % under it; the exit fills at the next bar's open
    assert exit_.decision_time_ms == bars[8].close_time_ms and exit_.fill.fill_time_ms == bars[9].open_time_ms
    assert result.per_bar[-1].position_quantity == 0, "and the long is not opened again while the base says long"
    assert [r.target_direction for r in result.per_bar[8:]] == ["flat"] * 12


# --------------------------------------------------------------------------------------
# the leakage tests of tests/test_lookahead.py, for every wrapper over the BOS/CHoCH rule
# --------------------------------------------------------------------------------------

CUT, AFTER = 800, 100


def _wrappers() -> dict[str, BaseStrategy]:
    def base() -> BaseStrategy:
        return build_strategy(load_strategy("bos_choch", "leg_following"), SYMBOL)

    return {
        "vol_scaled": VolScaled(base(), 0.60),
        "loss_limit": LossLimit(base(), Decimal("0.02")),
        "regime_gate": RegimeGate(base()),
        "loss_brake": LossBrake(base(), 0.02),
        "lagged": Lagged(base(), 4),
    }


@pytest.mark.parametrize("name", ["vol_scaled", "loss_limit", "regime_gate", "loss_brake", "lagged"])
def test_a_wrapper_passes_the_truncation_and_the_shuffled_future_tests(tmp_path: Path, name: str) -> None:
    """``docs/E71_PROTOCOL.md`` section 12: what a run with a wrapper recorded up to a close does not change when
    the bars after it are cut off, or replaced by other bars. The whole harness, as ``tests/test_lookahead.py``."""
    from tests.harness_helpers import run_synthetic, synthetic_market

    start = START_MS - 40 * MS_PER_DAY
    bars = random_walk_bars(CUT + 1 + AFTER, seed=31, vol=0.006, start_ms=start, volume=Decimal("5000"))
    until = bars[CUT].close_time_ms
    scale = SimConfig(initial_equity_usd=Decimal(100_000))  # the signal-level scale: the wrapper's rule is what acts
    _, full = run_synthetic(tmp_path / "full", bars, scripted=_wrappers()[name], sim_config=scale, trial_id="full")
    _, short = run_synthetic(
        tmp_path / "short", bars[: CUT + 1], scripted=_wrappers()[name], sim_config=scale, trial_id="short"
    )
    assert _prefix(short, until) == _prefix(full, until)
    shuffled = shuffle_after(bars, CUT, seed=99)
    _, other = run_synthetic(
        tmp_path / "other",
        shuffled,
        data=synthetic_market(shuffled),
        scripted=_wrappers()[name],
        sim_config=scale,
        trial_id="other",
    )
    assert _prefix(other, until) == _prefix(full, until)
    if (
        name != "regime_gate"
    ):  # the label is UNKNOWN for 2,880 bars: the gate opens nothing on this fixture, by its rule
        assert len(full.fills) >= 4, f"{name}: the fixture trades"
    else:
        assert full.fills == [] and len(full.equity) == CUT + 1 + AFTER
