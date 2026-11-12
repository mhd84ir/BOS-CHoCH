"""The overlays of task E-71 (``docs/e71/addendum_1_phase3_candidates.md``): four per coin (sections 1 and 2) and
one for a book (section 3, :class:`BookBrake` at the end of the module).

An overlay wraps one single-symbol strategy of the catalog. At a close it asks the base first, exactly as the base
is asked without it, and may then change two things in the answer and nothing else: the **strength** of the signal
(a number in [0, 1] that multiplies the unit notional of a position the allocator opens at that close) and the
**target** (to ``flat``). It reads the bar that closed, the coin's regime label at that close and the position it
holds; it never sees a later bar and never builds an order, so the import boundary of ``cts/strategies`` holds for
it as for every strategy.

The overlays are **outside the catalog** (``cts/strategies/catalog.py`` builds none of them and no YAML names one):
they exist only where a runner injects them into the symbol-set harness, and no recorded run can reach them.

* ``vol_scaled`` — strength ``min(1, σ* / RV_t)``, ``RV_t`` the annualised 720-bar realised volatility of
  ``docs/HYPOTHESIS.md`` §4 (taken from a :class:`~cts.features.regime.RegimeDetector` of its own, so it is that
  number bit for bit); 1 until 720 returns exist.
* ``loss_limit`` — with a position open in the base's direction and ``±(close / entry − 1) ≤ −λ``, the target is
  ``flat``; the stopped direction stays closed until the base's target has changed once.
* ``regime_gate`` — strength 0 while the label is ``SIDEWAYS`` or ``UNKNOWN`` (§4: "no new exposure while the
  regime is SIDEWAYS or UNKNOWN; exits follow the variant's normal rules").
* ``loss_brake`` — a paper record of the base per unit of notional, without costs; with ``D_t`` its fall from its
  highest value over the 2,160 most recent closes, strength 1 below ``δ``, 0.5 from ``δ``, 0 from ``2δ``.

A strength below 1 acts only when a position is opened or reversed, because the allocator sizes at no other time; a
strength of 0 opens nothing while the closing half of a reversal still goes out (``cts/portfolio/allocator.py``).
Strengths are rounded to four decimals. Refused here: ``vol_scaled`` on ``tsm_12_1`` (family H5 in substance,
``docs/E71_PROTOCOL.md`` section 3.3) and ``loss_limit`` on ``buy_hold`` (its target never changes, so the rule
would make it one trade).
"""

from __future__ import annotations

from collections import deque
from collections.abc import Mapping
from decimal import Decimal, InvalidOperation
from typing import ClassVar, Final

from cts.core.types import Bar, Direction, Position, Regime, Signal, StructureSignal
from cts.features.regime import RegimeDetector
from cts.strategies.base import FLAT, LONG, SHORT, BaseStrategy, StrategyError, as_direction
from cts.strategies.portfolio import CloseView, PortfolioStrategy, is_hedged_book
from cts.strategies.tsm import TSM_STRATEGY_CLASSES

VOL_SCALED: Final[str] = "vol_scaled"
LOSS_LIMIT: Final[str] = "loss_limit"
REGIME_GATE: Final[str] = "regime_gate"
LOSS_BRAKE: Final[str] = "loss_brake"
OVERLAYS: Final[tuple[str, ...]] = (VOL_SCALED, LOSS_LIMIT, REGIME_GATE, LOSS_BRAKE)
#: the controls of Phase 4: run like an overlay, never counted as a candidate
LAGGED: Final[str] = "lagged"
CONTROLS: Final[tuple[str, ...]] = (LAGGED,)
#: the replay control of Phase 4: built from a recorded position path and not from a parameter (:class:`Replayed`)
REPLAY: Final[str] = "replay"
REPLAY_BASE: Final[str] = "buy_hold"
#: the regimes in which the gate of docs/HYPOTHESIS.md §4 admits no new exposure
GATED_REGIMES: Final[frozenset[Regime]] = frozenset({Regime.SIDEWAYS, Regime.UNKNOWN})
#: the closes the loss brake looks back over (90 days at 1 h); fixed by the addendum, not a parameter
BRAKE_WINDOW_BARS: Final[int] = 2_160
BOOK_BRAKE: Final[str] = "book_brake"
#: the lag control of a book (Phase 4): run like the book overlay, never counted as a candidate
BOOK_LAGGED: Final[str] = "book_lagged"
#: the in-window closes the book brake looks back over (30 days at 1 h) and the factor it applies; both fixed
BOOK_BRAKE_WINDOW_BARS: Final[int] = 720
BOOK_BRAKE_FACTOR: Final[Decimal] = Decimal("0.5")
STRENGTH_DECIMALS: Final[int] = 4
#: cells the protocol and the addendum exclude: (overlay, base strategy)
EXCLUDED_CELLS: Final[Mapping[tuple[str, str], str]] = {
    (VOL_SCALED, "tsm_12_1"): "volatility-scaled sizing on tsm_12_1 is family H5 in substance (E-71 protocol 3.3)",
    (LOSS_LIMIT, "buy_hold"): "buy-and-hold never changes its target, so a loss limit would make it one trade",
}


class OverlayStrategy(BaseStrategy):
    """A base strategy asked first, then one rule on its answer (module docstring)."""

    strategy: ClassVar[str] = "e71_overlay"
    variants: ClassVar[tuple[str, ...]] = ()

    def __init__(self, base: BaseStrategy, label: str = "") -> None:
        if isinstance(base, OverlayStrategy):
            raise StrategyError("an overlay wraps a strategy of the catalog, not another overlay")
        super().__init__(self.variants[0], base.symbol, None)
        self.base = base
        self._label = label

    @property
    def strategy_id(self) -> str:
        suffix = f":{self._label}" if self._label else ""
        return f"{self.base.strategy_id}+{self._variant}{suffix}"

    def on_bar(self, bar: Bar, structure: StructureSignal | None, regime: Regime, position: Position) -> Signal | None:
        # the base validates the bar, its order and the position, and advances exactly as it does on its own
        signal = self.base.on_bar(bar, structure, regime, position)
        self._last_close_time_ms = bar.close_time_ms
        self._bars_seen += 1
        base_target = None if signal is None else as_direction(signal.target_direction)
        self._observe(bar, base_target)
        if base_target is None:
            return None
        target, strength = self._adjust(bar, base_target, regime, position)
        return Signal(
            decision_time_ms=bar.close_time_ms,
            symbol=self._symbol,
            strategy_id=self.strategy_id,
            target_direction=target,
            strength=round(min(1.0, max(0.0, strength)), STRENGTH_DECIMALS),
        )

    def _target(
        self, bar: Bar, structure: StructureSignal | None, regime: Regime, position: Position
    ) -> Direction | None:
        raise StrategyError("an overlay answers through its base")

    def _observe(self, bar: Bar, base_target: Direction | None) -> None:
        """Every bar, warm-up included, before the answer: the overlay's own causal state."""

    def _adjust(self, bar: Bar, base_target: Direction, regime: Regime, position: Position) -> tuple[Direction, float]:
        """The target and the strength of this close's signal, given the base's target."""
        return base_target, 1.0

    def state_dict(self) -> dict[str, object]:
        return {**super().state_dict(), "base": self.base.state_dict()}


class VolScaled(OverlayStrategy):
    variants: ClassVar[tuple[str, ...]] = (VOL_SCALED,)

    def __init__(self, base: BaseStrategy, sigma_target: float, label: str = "") -> None:
        if not 0.0 < sigma_target < float("inf"):
            raise StrategyError("vol_scaled: sigma_target must be a positive number")
        super().__init__(base, label)
        self.sigma_target = sigma_target
        self._detector = RegimeDetector()  # for its RV30 alone; the label of the run stays the harness's

    def _observe(self, bar: Bar, base_target: Direction | None) -> None:
        self._detector.update(bar)

    def _adjust(self, bar: Bar, base_target: Direction, regime: Regime, position: Position) -> tuple[Direction, float]:
        rv = self._detector.rv_annual
        if rv is None or rv <= 0.0:  # not warm, or a window of unchanged closes: the base's own size
            return base_target, 1.0
        return base_target, min(1.0, self.sigma_target / rv)

    def _extra_state(self) -> dict[str, object]:
        return {"sigma_target": self.sigma_target, "rv_annual": self._detector.rv_annual}


class LossLimit(OverlayStrategy):
    variants: ClassVar[tuple[str, ...]] = (LOSS_LIMIT,)

    def __init__(self, base: BaseStrategy, limit: Decimal, label: str = "") -> None:
        if not isinstance(limit, Decimal) or not Decimal(0) < limit < Decimal(1):
            raise StrategyError("loss_limit: limit must be a Decimal in (0, 1)")
        super().__init__(base, label)
        self.limit = limit
        self._stopped: Direction | None = None  # the direction a stop closed, until the base's target changes

    def _adjust(self, bar: Bar, base_target: Direction, regime: Regime, position: Position) -> tuple[Direction, float]:
        if self._stopped is not None and base_target != self._stopped:
            self._stopped = None  # a new signal of the base: it is followed again
        if self._stopped is not None:
            return FLAT, 1.0
        if not position.is_flat and position.direction == base_target:
            move = bar.close / position.entry_price - 1
            gain = move if position.quantity > 0 else -move
            if gain <= -self.limit:
                self._stopped = base_target
                return FLAT, 1.0
        return base_target, 1.0

    def _extra_state(self) -> dict[str, object]:
        return {"limit": str(self.limit), "stopped": self._stopped}


class RegimeGate(OverlayStrategy):
    variants: ClassVar[tuple[str, ...]] = (REGIME_GATE,)

    def _adjust(self, bar: Bar, base_target: Direction, regime: Regime, position: Position) -> tuple[Direction, float]:
        return base_target, 0.0 if regime in GATED_REGIMES else 1.0


class LossBrake(OverlayStrategy):
    variants: ClassVar[tuple[str, ...]] = (LOSS_BRAKE,)

    def __init__(self, base: BaseStrategy, delta: float, label: str = "", *, window: int = BRAKE_WINDOW_BARS) -> None:
        if not 0.0 < delta < float("inf"):
            raise StrategyError("loss_brake: delta must be a positive number")
        if window < 1:
            raise StrategyError("loss_brake: the window must hold at least one close")
        super().__init__(base, label)
        self.delta = delta
        self.window = window
        self._paper = 0.0  # the base's result per unit of notional, close to close, without costs
        self._held = 0  # the sign of the base's last target: what the paper record holds into the next bar
        self._prev_close: Decimal | None = None
        self._index = 0
        self._peaks: deque[tuple[int, float]] = (
            deque()
        )  # (bar index, paper value), values decreasing: the rolling maximum

    @property
    def fall(self) -> float:
        """``D_t``: the paper record's fall from its highest value over the window's closes."""
        return self._peaks[0][1] - self._paper if self._peaks else 0.0

    def _observe(self, bar: Bar, base_target: Direction | None) -> None:
        if self._prev_close is not None and self._held != 0:
            self._paper += self._held * float(bar.close / self._prev_close - 1)
        self._prev_close = bar.close
        while self._peaks and self._peaks[-1][1] <= self._paper:
            self._peaks.pop()
        self._peaks.append((self._index, self._paper))
        while self._peaks[0][0] <= self._index - self.window:
            self._peaks.popleft()
        self._index += 1
        if base_target is not None:  # no opinion keeps what the base held
            self._held = 1 if base_target == LONG else -1 if base_target == SHORT else 0

    def _adjust(self, bar: Bar, base_target: Direction, regime: Regime, position: Position) -> tuple[Direction, float]:
        fall = self.fall
        if fall >= 2 * self.delta:
            return base_target, 0.0
        return base_target, 0.5 if fall >= self.delta else 1.0

    def _extra_state(self) -> dict[str, object]:
        return {"delta": self.delta, "window": self.window, "paper": self._paper, "fall": self.fall}


class Lagged(OverlayStrategy):
    """A **control** of Phase 4 (``docs/E71_PROTOCOL.md`` section 12), not a candidate: the base's target, ``bars``
    closes late. Until that many closes have passed it is flat. A rule whose result needs its first bar, or improves
    when its signal is delayed, is flagged by it; it is never counted among the variants of the acceptance rule."""

    variants: ClassVar[tuple[str, ...]] = (LAGGED,)

    def __init__(self, base: BaseStrategy, bars: int, label: str = "") -> None:
        if isinstance(bars, bool) or not isinstance(bars, int) or bars < 1:
            raise StrategyError("lagged: bars must be a whole number of closes, at least 1")
        super().__init__(base, label)
        self.bars = bars
        self._targets: deque[Direction] = deque()

    def _adjust(self, bar: Bar, base_target: Direction, regime: Regime, position: Position) -> tuple[Direction, float]:
        self._targets.append(base_target)
        if len(self._targets) <= self.bars:
            return FLAT, 1.0
        return self._targets.popleft(), 1.0

    def _extra_state(self) -> dict[str, object]:
        return {"bars": self.bars, "pending": list(self._targets)}


class Replayed(OverlayStrategy):
    """A **control** of Phase 4 (``docs/E71_PROTOCOL.md`` section 12), not a candidate: a recorded position path held
    on the bars of this run. ``schedule`` maps the close time of a decision to the side and the strength the path
    holds during the next bar; at a close it does not name the answer is flat. The base is ``buy_hold``, which
    answers at every close, and its answer is replaced whole: the control is the path and nothing of a rule. It
    reads no bar beyond the close it answers at, because the schedule was fixed before the run began."""

    variants: ClassVar[tuple[str, ...]] = (REPLAY,)

    def __init__(self, base: BaseStrategy, schedule: Mapping[int, tuple[Direction, float]], label: str = "") -> None:
        if base.strategy != REPLAY_BASE:
            raise StrategyError(
                f"replay: the base is {REPLAY_BASE}, whose answer the path replaces, not {base.strategy}"
            )
        for close_time_ms, (side, strength) in schedule.items():
            if isinstance(close_time_ms, bool) or not isinstance(close_time_ms, int):
                raise StrategyError("replay: the schedule is keyed by close times in ms")
            if side not in (LONG, SHORT) or not 0.0 < strength <= 1.0:
                raise StrategyError("replay: an entry of the schedule is a side and a strength in (0, 1]")
        super().__init__(base, label)
        self._schedule = dict(schedule)

    def _adjust(self, bar: Bar, base_target: Direction, regime: Regime, position: Position) -> tuple[Direction, float]:
        return self._schedule.get(bar.close_time_ms, (FLAT, 1.0))

    def _extra_state(self) -> dict[str, object]:
        return {"scheduled_closes": len(self._schedule)}


def _number(params: Mapping[str, object], key: str, overlay: str) -> Decimal:
    raw = params.get(key)
    if isinstance(raw, bool) or not isinstance(raw, str | int | float | Decimal):
        raise StrategyError(f"{overlay}: parameter {key!r} is required and must be a number")
    try:
        value = Decimal(str(raw))
    except InvalidOperation as exc:
        raise StrategyError(f"{overlay}: parameter {key!r} is not a number: {raw!r}") from exc
    if not value.is_finite():
        raise StrategyError(f"{overlay}: parameter {key!r} must be finite")
    return value


#: the one parameter of each overlay (``None``: it has none)
OVERLAY_PARAMETER: Final[Mapping[str, str | None]] = {
    VOL_SCALED: "sigma_target",
    LOSS_LIMIT: "limit",
    REGIME_GATE: None,
    LOSS_BRAKE: "delta",
    LAGGED: "bars",
}


def build_overlay(name: str, base: BaseStrategy, params: Mapping[str, object]) -> OverlayStrategy:
    """The overlay or control ``name`` on ``base`` with exactly its own parameter; an excluded cell is refused."""
    if name == REPLAY:
        raise StrategyError("replay is built from a recorded path (Replayed), not from a parameter")
    if name not in OVERLAYS and name not in CONTROLS:
        raise StrategyError(f"unknown overlay {name!r}; one of {(*OVERLAYS, *CONTROLS)}")
    excluded = EXCLUDED_CELLS.get((name, base.strategy))
    if excluded is not None:
        raise StrategyError(f"{name} on {base.strategy_id} is not run: {excluded}")
    key = OVERLAY_PARAMETER[name]
    expected = set() if key is None else {key}
    if set(params) != expected:
        raise StrategyError(f"{name}: parameters must be exactly {sorted(expected)}, got {sorted(params)}")
    if name == REGIME_GATE:
        return RegimeGate(base)
    assert key is not None
    value = _number(params, key, name)
    label = str(params[key])
    if name == LAGGED:
        if value != value.to_integral_value():
            raise StrategyError(f"lagged: parameter 'bars' must be a whole number, got {params[key]!r}")
        return Lagged(base, int(value), label)
    if name == VOL_SCALED:
        return VolScaled(base, float(value), label)
    if name == LOSS_LIMIT:
        return LossLimit(base, value, label)
    return LossBrake(base, float(value), label)


# --------------------------------------------------------------------------------------
# the book overlay (addendum section 3)
# --------------------------------------------------------------------------------------


class BookBrake:
    """``book_brake``: a portfolio strategy asked first; at a decision its target weights are halved when the book's
    equity is at least ``θ`` under its highest value over the 720 most recent in-window closes.

    It is a :class:`~cts.strategies.portfolio.PortfolioStrategy` itself: the weights allocator, the risk engine and
    every limit of the run act on its weights as they act on the base's. Its decision record is the base's with one
    key added, so the analytics that read a base's record read this one."""

    def __init__(
        self, base: PortfolioStrategy, theta: Decimal, label: str = "", *, window: int = BOOK_BRAKE_WINDOW_BARS
    ) -> None:
        if isinstance(base, BookBrake):
            raise StrategyError("an overlay wraps a strategy of the catalog, not another overlay")
        if not isinstance(theta, Decimal) or not Decimal(0) < theta < Decimal(1):
            raise StrategyError("book_brake: theta must be a Decimal in (0, 1)")
        if window < 1:
            raise StrategyError("book_brake: the window must hold at least one close")
        self.base = base
        self.theta = theta
        self.window = window
        self._label = label
        self._index = 0
        self._peaks: deque[tuple[int, Decimal]] = deque()  # (close index, equity), equities decreasing
        self._drawdown = Decimal(0)
        self._braked = False

    @property
    def strategy_id(self) -> str:
        suffix = f":{self._label}" if self._label else ""
        return f"{self.base.strategy_id}+{BOOK_BRAKE}{suffix}"

    @property
    def hedged_book(self) -> bool:
        return is_hedged_book(self.base)

    @property
    def drawdown(self) -> Decimal:
        """``D_t`` at the last in-window close seen."""
        return self._drawdown

    def on_close(self, view: CloseView) -> Mapping[str, Decimal] | None:
        if view.in_window:
            equity = view.equity_usd
            while self._peaks and self._peaks[-1][1] <= equity:
                self._peaks.pop()
            self._peaks.append((self._index, equity))
            while self._peaks[0][0] <= self._index - self.window:
                self._peaks.popleft()
            self._index += 1
            peak = self._peaks[0][1]
            self._drawdown = (peak - equity) / peak if peak > 0 else Decimal(0)
        weights = self.base.on_close(view)
        if weights is None:
            return None
        self._braked = view.in_window and self._drawdown >= self.theta
        if not self._braked:
            return weights
        return {symbol: weight * BOOK_BRAKE_FACTOR for symbol, weight in weights.items()}

    def decision_record(self) -> dict[str, object]:
        record_of_base = getattr(self.base, "decision_record", None)
        record: dict[str, object] = dict(record_of_base()) if callable(record_of_base) else {}
        record["e71_book_brake"] = {
            "theta": str(self.theta),
            "drawdown": str(self._drawdown),
            "factor": str(BOOK_BRAKE_FACTOR if self._braked else Decimal(1)),
        }
        return record

    def state_dict(self) -> dict[str, object]:
        return {
            "strategy_id": self.strategy_id,
            "theta": str(self.theta),
            "window": self.window,
            "drawdown": str(self._drawdown),
            "base": self.base.state_dict(),
        }

    def load_state(self, state: dict[str, object]) -> None:
        raise StrategyError("a book overlay is not restored from a checkpoint")


class BookLagged:
    """A **control** of Phase 4 (``docs/e71/addendum_4_book_controls.md`` section 2), not a candidate: the base
    book's decision, handed to the allocator ``bars`` closes after the base made it. The base is asked at every
    close exactly as it is asked without the control and decides on what it knows then; nothing of it is computed
    again at the later close, where the allocator sizes the weights with the equity and the prices of that close.
    Closes before the window pass through unchanged (the harness acts on none of them)."""

    def __init__(self, base: PortfolioStrategy, bars: int, label: str = "") -> None:
        if isinstance(base, BookBrake | BookLagged):
            raise StrategyError("an overlay wraps a strategy of the catalog, not another overlay")
        if isinstance(bars, bool) or not isinstance(bars, int) or bars < 1:
            raise StrategyError("book_lagged: bars must be a whole number of closes, at least 1")
        self.base = base
        self.bars = bars
        self._label = label
        # (the close the base answered at, its answer, its decision record), oldest first
        self._pending: deque[tuple[int, Mapping[str, Decimal] | None, dict[str, object]]] = deque()
        self._record: dict[str, object] = {}

    @property
    def strategy_id(self) -> str:
        suffix = f":{self._label}" if self._label else ""
        return f"{self.base.strategy_id}+{BOOK_LAGGED}{suffix}"

    @property
    def hedged_book(self) -> bool:
        return is_hedged_book(self.base)

    def on_close(self, view: CloseView) -> Mapping[str, Decimal] | None:
        weights = self.base.on_close(view)
        if not view.in_window:
            return weights
        record_of_base = getattr(self.base, "decision_record", None)
        record: dict[str, object] = dict(record_of_base()) if weights is not None and callable(record_of_base) else {}
        self._pending.append((view.close_time_ms, weights, record))
        if len(self._pending) <= self.bars:
            return None
        decided_ms, late, record = self._pending.popleft()
        if late is not None:
            self._record = {**record, "e71_book_lagged": {"bars": self.bars, "decided_close_time_ms": decided_ms}}
        return late

    def decision_record(self) -> dict[str, object]:
        return dict(self._record)

    def state_dict(self) -> dict[str, object]:
        return {
            "strategy_id": self.strategy_id,
            "bars": self.bars,
            "pending": len(self._pending),
            "base": self.base.state_dict(),
        }

    def load_state(self, state: dict[str, object]) -> None:
        raise StrategyError("a book control is not restored from a checkpoint")


def build_book_overlay(name: str, base: PortfolioStrategy, params: Mapping[str, object]) -> BookBrake | BookLagged:
    """The book overlay ``name`` (``book_brake``, or the control ``book_lagged``) on ``base`` with exactly its own
    parameter."""
    if name not in (BOOK_BRAKE, BOOK_LAGGED):
        raise StrategyError(f"unknown book overlay {name!r}; only {BOOK_BRAKE!r} and the control {BOOK_LAGGED!r}")
    if base.strategy_id.split("/")[0] in TSM_STRATEGY_CLASSES:
        raise StrategyError(f"{name} on {base.strategy_id} is not run: a strategy of the closed family H5")
    key = "theta" if name == BOOK_BRAKE else "bars"
    if set(params) != {key}:
        raise StrategyError(f"{name}: parameters must be exactly [{key!r}], got {sorted(params)}")
    value = _number(params, key, name)
    if name == BOOK_BRAKE:
        return BookBrake(base, value, str(params[key]))
    if value != value.to_integral_value():
        raise StrategyError(f"book_lagged: parameter 'bars' must be a whole number, got {params[key]!r}")
    return BookLagged(base, int(value), str(params[key]))


__all__ = [
    "BOOK_BRAKE",
    "BOOK_BRAKE_FACTOR",
    "BOOK_BRAKE_WINDOW_BARS",
    "BOOK_LAGGED",
    "BRAKE_WINDOW_BARS",
    "CONTROLS",
    "BookBrake",
    "BookLagged",
    "build_book_overlay",
    "EXCLUDED_CELLS",
    "GATED_REGIMES",
    "LAGGED",
    "LOSS_BRAKE",
    "LOSS_LIMIT",
    "OVERLAYS",
    "OVERLAY_PARAMETER",
    "REGIME_GATE",
    "REPLAY",
    "REPLAY_BASE",
    "VOL_SCALED",
    "Lagged",
    "LossBrake",
    "LossLimit",
    "OverlayStrategy",
    "RegimeGate",
    "Replayed",
    "VolScaled",
    "build_overlay",
]
