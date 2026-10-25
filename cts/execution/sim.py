"""Bar-driven fill simulator implementing every rule of plan G.1 (task E-16).

Per decision bar *t* (close) the harness drives the venue in this order on bar *t+1*:

1. :meth:`SimulatedExchange.on_bar_open` fills every queued market order at
   ``open × (1 ± s)`` (buy ``+``, sell ``−``; ``s`` = slippage × cost multiplier),
   full when its notional is at most ``participation_cap × quote_volume`` of the bar,
   otherwise up to the cap with the excess rejected and logged; quantities are rounded
   **down** to ``quantity_step``; a reduce-only order never flips the position; taker
   fee on every fill (× cost multiplier). An order queued at the close of *t* fills no
   earlier than the open of *t+1* (asserted).
2. :meth:`SimulatedExchange.on_settlements` applies funding for every settlement instant
   inside ``[open, close]`` of the bar to the position open at that instant:
   ``payment = signed_notional × rate`` (long pays when the rate is positive), notional
   at the mark price **known at the settlement instant**: the close of the most recent
   mark bar that ended at or before ``settlement_ms`` (for a settlement at a bar open,
   the previous bar's mark close), falling back to the previous kline close with
   ``quality_flag = "mark_missing"`` when no such mark bar exists (and to the bar's own
   open when there is no previous kline either). docs/HYPOTHESIS.md §1 wrote "mark close
   of the settlement bar", which is up to an hour *after* the settlement; the causal
   reading is recorded in docs/HYPOTHESIS_ERRATA.md (the frozen document is not edited).
   The harness applies settlements that fall at a bar's open *before* that bar's fills, so
   a position opened by a fill at 08:00:00.000 does not pay the 08:00 settlement.
3. :meth:`SimulatedExchange.on_bar_close` records the close (the decision price of the
   next orders) and runs the liquidation check against the mark close (same fallback):
   equity at the mark at or below the maintenance margin liquidates every position at
   the mark with a penalty fee; equity at or below zero is :class:`BankruptError`.
   For a symbol set (E-45) the harness marks every symbol first
   (``on_bar_close(..., check_liquidation=False)``) and then runs
   :meth:`SimulatedExchange.check_liquidation` **once per close on the whole cross-margined
   account**: the maintenance margin is the sum over every open position at its mark (the
   mark close of the symbols that closed, the latest known mark of the others) and is
   compared with the account's equity at those marks; a breach liquidates every position.
   With one position the two checks coincide to the digit (the single-symbol goldens).

Quantities are rounded down to the symbol's exchange step size (``LOT_SIZE.stepSize``,
E-45) when the harness hands one in (``quantity_steps``), else to the execution config's
``quantity_step``.

Fill-within-range invariant (plan G.2): the fill price must lie within the fill bar's
``[low, high]`` or :class:`SimulationError` is raised. On BTCUSDT 1h validation data the
slippage-adjusted price alone would leave the range on ≈ 6 % of bars (bars that open at
their extreme; measured 663 buy-side / 710 sell-side of 11,664 bars), so the simulator
**clamps** the slippage to the bar's extreme in that case, flags the fill
``slippage_clamped`` and counts it; the open itself is always inside the range of a
sane bar, so the invariant is then checked, never bypassed. An order whose fill bar is
``invalid_ohlc`` is rejected instead of filled.
"""

from __future__ import annotations

import dataclasses
from collections import deque
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import ROUND_DOWN, Decimal
from pathlib import Path
from typing import Final

from cts.config.loader import ConfigError, config_hash, load_yaml
from cts.core.types import ZERO, ApprovedOrder, Bar, Fill
from cts.execution.book import PortfolioState, quantize_money
from cts.execution.oms import ExchangeSnapshot, OrderManagementSystem, UnapprovedOrderError

DEFAULT_EXECUTION_CONFIG_PATH: Final[Path] = (
    Path(__file__).resolve().parents[2] / "config" / "execution" / "phase1.yaml"
)
REDUCE_ONLY_TOLERANCE: Final[Decimal] = Decimal("1e-9")
ONE: Final[Decimal] = Decimal(1)

#: ``mark_known_at(ts_ms)`` → the most recent mark bar that ended at or before ``ts_ms`` (or ``None``).
MarkLookup = Callable[[int], "Bar | None"]


class SimulationError(RuntimeError):
    """An impossible fill or an inconsistent venue state: a bug, never a trade."""


class BankruptError(SimulationError):
    """Equity fell to or below zero after a liquidation; the run ends and the trial fails."""


@dataclass(frozen=True, slots=True)
class SimConfig:
    taker_fee_rate: Decimal = Decimal("0.0004")
    maker_fee_rate: Decimal = Decimal("0.0002")
    slippage_rate: Decimal = Decimal("0.0002")
    participation_cap: Decimal = Decimal("0.001")
    maintenance_margin_rate: Decimal = Decimal("0.004")
    liquidation_fee_rate: Decimal = Decimal("0.0125")
    initial_equity_usd: Decimal = Decimal("2000")
    compounding: bool = False
    cost_multiplier: Decimal = ONE
    quantity_step: Decimal = Decimal("0.00000001")
    config_hash: str = ""
    source: str = "<defaults>"

    def __post_init__(self) -> None:
        for name in (
            "taker_fee_rate",
            "maker_fee_rate",
            "slippage_rate",
            "participation_cap",
            "maintenance_margin_rate",
            "liquidation_fee_rate",
            "cost_multiplier",
        ):
            value = getattr(self, name)
            if not isinstance(value, Decimal) or not value.is_finite() or value < ZERO:
                raise ConfigError(f"{name} must be a finite non-negative Decimal, got {value!r}")
        if self.initial_equity_usd <= ZERO or self.quantity_step <= ZERO:
            raise ConfigError("initial_equity_usd and quantity_step must be positive")
        if not self.config_hash:
            object.__setattr__(self, "config_hash", config_hash(self.as_dict()))

    def as_dict(self) -> dict[str, object]:
        return {
            "taker_fee_rate": str(self.taker_fee_rate),
            "maker_fee_rate": str(self.maker_fee_rate),
            "slippage_rate": str(self.slippage_rate),
            "participation_cap": str(self.participation_cap),
            "maintenance_margin_rate": str(self.maintenance_margin_rate),
            "liquidation_fee_rate": str(self.liquidation_fee_rate),
            "initial_equity_usd": str(self.initial_equity_usd),
            "compounding": self.compounding,
            "cost_multiplier": str(self.cost_multiplier),
            "quantity_step": str(self.quantity_step),
        }

    @property
    def effective_taker_fee_rate(self) -> Decimal:
        return self.taker_fee_rate * self.cost_multiplier

    @property
    def effective_slippage_rate(self) -> Decimal:
        return self.slippage_rate * self.cost_multiplier

    def with_cost_multiplier(self, multiplier: Decimal) -> SimConfig:
        return dataclasses.replace(self, cost_multiplier=multiplier, config_hash="")

    @classmethod
    def from_yaml(
        cls, path: str | Path = DEFAULT_EXECUTION_CONFIG_PATH, *, cost_multiplier: Decimal = ONE
    ) -> SimConfig:
        data = load_yaml(path)
        raw = data.get("execution")
        if not isinstance(raw, Mapping):
            raise ConfigError(f"{path}: top-level 'execution' mapping is required")
        known = {
            "taker_fee_rate",
            "maker_fee_rate",
            "slippage_rate",
            "participation_cap",
            "maintenance_margin_rate",
            "liquidation_fee_rate",
            "initial_equity_usd",
            "compounding",
            "quantity_step",
        }
        unknown = sorted(set(map(str, raw)) - known)
        missing = sorted(known - set(map(str, raw)))
        if unknown or missing:
            raise ConfigError(f"{path}: unknown keys {unknown}, missing keys {missing}")
        compounding = raw["compounding"]
        if not isinstance(compounding, bool):
            raise ConfigError(f"{path}: compounding must be a bool")

        def dec(key: str) -> Decimal:
            value = raw[key]
            if isinstance(value, bool) or not isinstance(value, int | float | str):
                raise ConfigError(f"{path}: {key} must be a number")
            return Decimal(str(value))

        return cls(
            taker_fee_rate=dec("taker_fee_rate"),
            maker_fee_rate=dec("maker_fee_rate"),
            slippage_rate=dec("slippage_rate"),
            participation_cap=dec("participation_cap"),
            maintenance_margin_rate=dec("maintenance_margin_rate"),
            liquidation_fee_rate=dec("liquidation_fee_rate"),
            initial_equity_usd=dec("initial_equity_usd"),
            compounding=compounding,
            cost_multiplier=cost_multiplier,
            quantity_step=dec("quantity_step"),
            source=str(path),
        )


@dataclass(frozen=True, slots=True)
class FillEvent:
    """A fill plus what the simulator knew about it (not part of the ``Fill`` contract).

    ``slippage_usd`` is ``|fill price − bar open| × quantity``: the cost of the slippage model on this
    fill, so that the analytics (E-19) can add fees and slippage back to obtain the zero-cost
    (gross) equity curve of experiment E2 without a second run.
    """

    fill: Fill
    decision_time_ms: int
    bar_open_time_ms: int
    requested_notional_usd: Decimal
    filled_notional_usd: Decimal
    slippage_clamped: bool
    reduce_only: bool
    strategy_id: str
    bar_open_price: Decimal = ZERO
    slippage_usd: Decimal = ZERO


@dataclass(frozen=True, slots=True)
class RejectedExcess:
    client_order_id: str
    bar_open_time_ms: int
    requested_notional_usd: Decimal
    filled_notional_usd: Decimal
    rejected_notional_usd: Decimal
    cap_notional_usd: Decimal
    reason: str


@dataclass(frozen=True, slots=True)
class FundingEvent:
    settlement_ms: int
    symbol: str
    rate: Decimal
    price: Decimal
    price_source: str
    quality_flag: str
    position_quantity: Decimal
    notional_usd: Decimal
    payment_usd: Decimal


@dataclass(frozen=True, slots=True)
class LiquidationLeg:
    """One position's inputs to a liquidation check (E-45: the cross-margin check keeps every symbol's)."""

    symbol: str
    mark_price: Decimal
    price_source: str
    quantity: Decimal
    maintenance_margin_usd: Decimal


@dataclass(frozen=True, slots=True)
class LiquidationEvent:
    """``mark_price`` / ``price_source`` are the first leg's (symbol order); ``maintenance_margin_usd`` is the sum."""

    ts_ms: int
    mark_price: Decimal
    price_source: str
    equity_before_usd: Decimal
    maintenance_margin_usd: Decimal
    fills: tuple[Fill, ...]
    equity_after_usd: Decimal
    legs: tuple[LiquidationLeg, ...] = ()


@dataclass(frozen=True, slots=True)
class ForcedCloseEvent:
    """A symbol's data ended (delisting, rename, trailing hole) while the venue still held something of it (E-43).

    The position is closed at the close of the symbol's last traded bar at ``close × (1 ∓ slippage_multiplier × s)``
    (clamped to the bar's range, taker fee), every order of the symbol still queued is cancelled, and the harness
    writes an audit line. ``fill`` is ``None`` when the symbol was flat and only orders were cancelled.
    """

    ts_ms: int
    symbol: str
    reason: str
    close_price: Decimal
    slippage_multiplier: Decimal
    position_quantity: Decimal
    fill: Fill | None
    slippage_clamped: bool
    cancelled_orders: tuple[str, ...]
    equity_after_usd: Decimal


@dataclass(slots=True)
class _Queued:
    order: ApprovedOrder
    decision_close: Decimal | None


@dataclass(slots=True)
class SimStats:
    fills: int = 0
    clamped_fills: int = 0
    rejected_excess: int = 0
    rejected_orders: int = 0
    mark_missing: int = 0
    funding_events: int = 0
    liquidations: int = 0
    forced_closes: int = 0
    capacity_limited: bool = False
    fills_log: list[FillEvent] = field(default_factory=list)
    excess_log: list[RejectedExcess] = field(default_factory=list)
    funding_log: list[FundingEvent] = field(default_factory=list)
    liquidation_log: list[LiquidationEvent] = field(default_factory=list)
    forced_close_log: list[ForcedCloseEvent] = field(default_factory=list)


class SimulatedExchange:
    """``ExecutionAdapter`` for backtests; owns the order queue and its own position ledger for reconciliation."""

    def __init__(
        self,
        config: SimConfig,
        book: PortfolioState,
        oms: OrderManagementSystem,
        *,
        quantity_steps: Mapping[str, Decimal] | None = None,
    ) -> None:
        self.config = config
        self.book = book
        self.oms = oms
        self.quantity_steps: dict[str, Decimal] = dict(quantity_steps or {})
        for symbol, step in self.quantity_steps.items():
            if not isinstance(step, Decimal) or not step.is_finite() or step <= ZERO:
                raise SimulationError(f"quantity step of {symbol} must be a positive Decimal, got {step!r}")
        self._queue: deque[_Queued] = deque()
        self._positions: dict[str, Decimal] = {}
        self._last_close: dict[str, Decimal] = {}
        self._last_ts: int = 0
        self.stats = SimStats()

    def quantity_step_for(self, symbol: str) -> Decimal:
        """The symbol's exchange step size when known (E-45), else the execution config's ``quantity_step``."""
        return self.quantity_steps.get(symbol, self.config.quantity_step)

    # ---- ExecutionAdapter ----------------------------------------------------------------

    def place(self, order: ApprovedOrder) -> None:
        if not isinstance(order, ApprovedOrder):
            raise TypeError("the simulator accepts only ApprovedOrder instances handed over by the OMS")
        if not self.oms.ledger.is_consumed(order.nonce, order.intent.intent_hash()):
            raise UnapprovedOrderError("order was not consumed from the approval ledger by the OMS")
        if order.issued_at_ms < self._last_ts:
            raise SimulationError("an order cannot be issued before the last bar the venue has seen")
        self._queue.append(_Queued(order, self._last_close.get(order.intent.symbol)))

    def cancel(self, client_order_id: str) -> None:
        self._queue = deque(q for q in self._queue if q.order.client_order_id != client_order_id)

    def snapshot(self) -> ExchangeSnapshot:
        return ExchangeSnapshot(
            ts_ms=self._last_ts,
            positions={s: q for s, q in self._positions.items() if q != ZERO},
            open_orders=tuple(q.order.client_order_id for q in self._queue),
        )

    @property
    def pending(self) -> int:
        return len(self._queue)

    def position_quantity(self, symbol: str) -> Decimal:
        return self._positions.get(symbol, ZERO)

    # ---- bar open: fills -----------------------------------------------------------------

    def on_bar_open(self, bar: Bar) -> list[Fill]:
        fills: list[Fill] = []
        queue, self._queue = self._queue, deque()
        cap = self.config.participation_cap * bar.quote_volume
        for item in queue:
            order = item.order
            intent = order.intent
            if intent.symbol != bar.symbol:
                self._queue.append(item)  # another symbol's bar: keep waiting
                continue
            if bar.open_time_ms <= order.issued_at_ms:
                raise SimulationError(
                    f"{order.client_order_id}: fill bar opens at {bar.open_time_ms} but the order was issued at "
                    f"{order.issued_at_ms}; fills happen at the open of the next bar or later"
                )
            if bar.quality_flag == "invalid_ohlc" or not bar.ohlc_is_consistent():
                self.oms.reject(order.client_order_id, bar.open_time_ms, "fill_bar_invalid_ohlc")
                self.stats.rejected_orders += 1
                continue
            if cap <= ZERO:
                self.oms.reject(order.client_order_id, bar.open_time_ms, "zero_volume_bar")
                self.stats.rejected_orders += 1
                continue

            price, clamped = self._fill_price(bar, intent.side)
            if not (bar.low <= price <= bar.high):
                raise SimulationError(f"{order.client_order_id}: fill price {price} outside [{bar.low}, {bar.high}]")

            requested = order.notional_usd
            allowed = min(requested, cap)
            quantity = (allowed / price).quantize(self.quantity_step_for(intent.symbol), rounding=ROUND_DOWN)
            if intent.reduce_only:
                quantity = self._reduce_only_quantity(intent.symbol, order, item.decision_close, quantity, price)
            if quantity <= ZERO:
                self.oms.reject(order.client_order_id, bar.open_time_ms, "quantity_rounds_to_zero")
                self.stats.rejected_orders += 1
                continue
            filled_notional = quantity * price
            fee = quantize_money(filled_notional * self.config.effective_taker_fee_rate)
            fill = Fill(
                client_order_id=order.client_order_id,
                fill_time_ms=bar.open_time_ms,
                symbol=intent.symbol,
                side=intent.side,
                price=price,
                quantity=quantity,
                fee_usd=fee,
                is_maker=False,
                is_liquidation=False,
            )
            excess = requested - cap if requested > cap else ZERO
            complete = excess <= ZERO
            self._book_fill(fill)
            self.oms.on_fill(fill, complete=complete)
            fills.append(fill)
            self.stats.fills += 1
            if clamped:
                self.stats.clamped_fills += 1
            self.stats.fills_log.append(
                FillEvent(
                    fill=fill,
                    decision_time_ms=intent.decision_time_ms,
                    bar_open_time_ms=bar.open_time_ms,
                    requested_notional_usd=requested,
                    filled_notional_usd=filled_notional,
                    slippage_clamped=clamped,
                    reduce_only=intent.reduce_only,
                    strategy_id=intent.strategy_id,
                    bar_open_price=bar.open,
                    slippage_usd=quantize_money(abs(price - bar.open) * quantity),
                )
            )
            if not complete:
                self.oms.cancel(order.client_order_id, bar.open_time_ms, "participation_cap_excess_rejected")
                self.stats.rejected_excess += 1
                self.stats.capacity_limited = True
                self.stats.excess_log.append(
                    RejectedExcess(
                        client_order_id=order.client_order_id,
                        bar_open_time_ms=bar.open_time_ms,
                        requested_notional_usd=requested,
                        filled_notional_usd=filled_notional,
                        rejected_notional_usd=excess,
                        cap_notional_usd=cap,
                        reason="participation_cap",
                    )
                )
        self._last_ts = max(self._last_ts, bar.open_time_ms)
        return fills

    def _fill_price(self, bar: Bar, side: str) -> tuple[Decimal, bool]:
        s = self.config.effective_slippage_rate
        if side == "buy":
            raw = bar.open * (ONE + s)
            return (bar.high, True) if raw > bar.high else (raw, False)
        raw = bar.open * (ONE - s)
        return (bar.low, True) if raw < bar.low else (raw, False)

    def _reduce_only_quantity(
        self, symbol: str, order: ApprovedOrder, decision_close: Decimal | None, quantity: Decimal, price: Decimal
    ) -> Decimal:
        """Never flip: cap at the open position; a request sized to the whole position closes it exactly."""
        held = abs(self._positions.get(symbol, ZERO))
        if held <= ZERO:
            return ZERO
        if decision_close is not None and decision_close > ZERO:
            requested = order.notional_usd / decision_close
            if requested >= held * (ONE - REDUCE_ONLY_TOLERANCE):
                return held
            return min(requested.quantize(self.quantity_step_for(symbol), rounding=ROUND_DOWN), held)
        return min(quantity, held)

    def _book_fill(self, fill: Fill) -> None:
        signed = fill.quantity if fill.side == "buy" else -fill.quantity
        self._positions[fill.symbol] = self._positions.get(fill.symbol, ZERO) + signed
        self.book.apply_fill(fill)

    # ---- funding -------------------------------------------------------------------------

    def on_settlements(
        self,
        bar: Bar,
        settlements: Sequence[tuple[int, Decimal]],
        *,
        mark_known_at: MarkLookup,
        prev_bar: Bar | None,
        allow_before_open: bool = False,
    ) -> list[FundingEvent]:
        """Apply every ``(settlement_ms, rate)`` lying inside the bar to the position open at that instant.

        The caller decides *when* inside the bar this runs (the harness applies settlements at the
        bar's open before that bar's fills); the notional is valued at the mark price known at the
        settlement instant (``mark_known_at``), else at ``prev_bar``'s close flagged ``mark_missing``.
        With ``allow_before_open`` (the symbol-set harness, E-43) a settlement that fell inside a gap
        of this symbol's bars — after ``prev_bar`` and before this bar's open — is accepted too: it is
        due since the previous close and is charged on the position carried through the gap.
        """
        events: list[FundingEvent] = []
        earliest = bar.open_time_ms
        if allow_before_open:
            earliest = prev_bar.close_time_ms + 1 if prev_bar is not None else 0
        for settlement_ms, rate in settlements:
            if not (earliest <= settlement_ms <= bar.close_time_ms):
                raise SimulationError(f"settlement {settlement_ms} outside bar {bar.open_time_ms}..{bar.close_time_ms}")
            quantity = self._positions.get(bar.symbol, ZERO)
            if quantity == ZERO:
                continue
            price, source, flag = self._price_known_at(settlement_ms, bar, mark_known_at, prev_bar)
            notional = quantity * price
            payment = quantize_money(notional * rate)
            self.book.apply_funding(bar.symbol, payment, settlement_ms)
            event = FundingEvent(settlement_ms, bar.symbol, rate, price, source, flag, quantity, notional, payment)
            events.append(event)
            self.stats.funding_events += 1
            self.stats.funding_log.append(event)
        return events

    def _price_known_at(
        self, ts_ms: int, bar: Bar, mark_known_at: MarkLookup, prev_bar: Bar | None
    ) -> tuple[Decimal, str, str]:
        """Mark close known at ``ts_ms``; else the previous kline close; else the bar's open (both flagged)."""
        mark = mark_known_at(ts_ms)
        if mark is not None and mark.close_time_ms <= ts_ms and mark.close > ZERO:
            return mark.close, "mark", "ok"
        self.stats.mark_missing += 1
        if prev_bar is not None and prev_bar.close_time_ms <= ts_ms and prev_bar.close > ZERO:
            return prev_bar.close, "close", "mark_missing"
        return bar.open, "open", "mark_missing"

    def _mark_at_close(self, bar: Bar, mark_bar: Bar | None) -> tuple[Decimal, str, str]:
        """The bar's own mark close (known at the bar close) for the liquidation check; kline close as fallback."""
        if mark_bar is not None and mark_bar.open_time_ms == bar.open_time_ms and mark_bar.close > ZERO:
            return mark_bar.close, "mark", "ok"
        self.stats.mark_missing += 1
        return bar.close, "close", "mark_missing"

    # ---- bar close: mark, liquidation --------------------------------------------------

    def on_bar_close(
        self, bar: Bar, mark_bar: Bar | None, *, check_liquidation: bool = True
    ) -> LiquidationEvent | None:
        """Record the close, mark the book and (by default) run the per-symbol liquidation check at the mark close.

        The symbol-set harness passes ``check_liquidation=False`` and runs :meth:`check_liquidation` once per close
        for the whole account after every symbol of the close is marked (E-45).
        """
        self._last_close[bar.symbol] = bar.close
        self._last_ts = max(self._last_ts, bar.close_time_ms)
        self.book.mark(bar.symbol, bar.close, bar.close_time_ms)
        if not check_liquidation:
            return None
        quantity = self._positions.get(bar.symbol, ZERO)
        if quantity == ZERO:
            return None
        mark, source, _flag = self._mark_at_close(bar, mark_bar)
        return self.check_liquidation(
            bar.close_time_ms, {bar.symbol: (mark, source)}, bar_open_time_ms=bar.open_time_ms, only=bar.symbol
        )

    def mark_close_for(self, bar: Bar, mark_bar: Bar | None) -> tuple[Decimal, str]:
        """``(mark, source)`` of a symbol that closed, for :meth:`check_liquidation` (counts a missing mark once)."""
        mark, source, _flag = self._mark_at_close(bar, mark_bar)
        return mark, source

    def check_liquidation(
        self,
        ts_ms: int,
        marks: Mapping[str, tuple[Decimal, str]],
        *,
        bar_open_time_ms: int,
        only: str | None = None,
    ) -> LiquidationEvent | None:
        """The cross-margin liquidation check of a USDT account (E-45; plan G.1 rule 3 for one position).

        Every open position (or only ``only``'s, the single-symbol rule) is valued at its mark — ``marks`` for the
        symbols that closed at ``ts_ms``, the book's latest mark for the others — and the maintenance margin is the
        sum of ``maintenance_margin_rate × |quantity| × mark`` over them. When the account's equity at those marks is
        at or below that sum, every one of them is liquidated at its mark with the penalty fee, one fill per symbol
        in symbol order. With a single position this is exactly the per-symbol rule.
        """
        symbols = sorted(s for s, q in self._positions.items() if q != ZERO and (only is None or s == only))
        if not symbols:
            return None
        legs: list[LiquidationLeg] = []
        # equity at the marks = cash + Σ qᵢ (markᵢ − entryᵢ) over the checked positions + the book's unrealized PnL of
        # the others (the single-symbol rule's "other positions at the book's marks"; zero when every position is
        # checked) — the same operations in the same order as the Phase-1 check, so one position is byte-identical
        equity_at_marks = self.book.cash_usd
        checked_unrealized = ZERO
        maintenance = ZERO
        for symbol in symbols:
            quantity = self._positions[symbol]
            position = self.book.position(symbol)
            if symbol in marks:
                mark, source = marks[symbol]
            else:
                latest = self.book.mark_price(symbol)
                if latest is None or latest <= ZERO:
                    raise SimulationError(f"{symbol}: an open position without a mark cannot be checked")
                mark, source = latest, "latest_close"
            equity_at_marks += quantity * (mark - position.entry_price)
            checked_unrealized += position.unrealized_pnl_usd
            leg_maintenance = self.config.maintenance_margin_rate * abs(quantity) * mark
            maintenance += leg_maintenance
            legs.append(LiquidationLeg(symbol, mark, source, quantity, leg_maintenance))
        equity_at_marks += self.book.unrealized_pnl_usd - checked_unrealized
        if equity_at_marks > maintenance:
            return None
        fills: list[Fill] = []
        for leg in legs:
            quantity = leg.quantity
            notional = abs(quantity) * leg.mark_price
            fill = Fill(
                client_order_id=f"liq-{ts_ms}-{leg.symbol}",
                fill_time_ms=ts_ms,
                symbol=leg.symbol,
                side="sell" if quantity > ZERO else "buy",
                price=leg.mark_price,
                quantity=abs(quantity),
                fee_usd=quantize_money(notional * self.config.liquidation_fee_rate),
                is_maker=False,
                is_liquidation=True,
            )
            self._book_fill(fill)
            fills.append(fill)
            self.stats.fills += 1
            self.stats.fills_log.append(
                FillEvent(fill, ts_ms, bar_open_time_ms, notional, notional, False, True, "liquidation")
            )
        self.stats.liquidations += 1
        event = LiquidationEvent(
            ts_ms=ts_ms,
            mark_price=legs[0].mark_price,
            price_source=legs[0].price_source,
            equity_before_usd=equity_at_marks,
            maintenance_margin_usd=maintenance,
            fills=tuple(fills),
            equity_after_usd=self.book.equity_usd,
            legs=tuple(legs),
        )
        self.stats.liquidation_log.append(event)
        if self.book.equity_usd <= ZERO:
            raise BankruptError(f"account bankrupt at {ts_ms}: equity {self.book.equity_usd}")
        return event

    # ---- a symbol's data ends (E-43) -----------------------------------------------------

    def has_queued(self, symbol: str) -> bool:
        """True while an order of ``symbol`` waits for its next bar (E-45: the delisting window asks once)."""
        return any(q.order.intent.symbol == symbol for q in self._queue)

    def cancel_symbol_orders(self, symbol: str, ts_ms: int, reason: str) -> tuple[str, ...]:
        """Cancel every queued order of ``symbol`` (there is no later bar of it to fill them)."""
        ids = tuple(q.order.client_order_id for q in self._queue if q.order.intent.symbol == symbol)
        self._queue = deque(q for q in self._queue if q.order.intent.symbol != symbol)
        for cid in ids:
            self.oms.cancel(cid, ts_ms, reason)
        return ids

    def force_close(
        self, bar: Bar, *, slippage_multiplier: Decimal = Decimal(2), reason: str = "data_ends"
    ) -> ForcedCloseEvent | None:
        """Close the symbol's position at the close of its last traded bar with ``slippage_multiplier × s`` slippage.

        A venue event like a liquidation, not an order: the exchange settles the positions of a contract it
        delists, and the harness has no later bar of the symbol to fill an exit at. The penalty slippage stands
        for the thin last session. Queued orders of the symbol are cancelled first. Returns ``None`` when there
        was nothing to close and nothing to cancel.
        """
        if slippage_multiplier < ZERO:
            raise SimulationError("slippage_multiplier must be non-negative")
        cancelled = self.cancel_symbol_orders(bar.symbol, bar.close_time_ms, f"symbol_ended:{reason}")
        quantity = self._positions.get(bar.symbol, ZERO)
        self._last_close[bar.symbol] = bar.close
        self._last_ts = max(self._last_ts, bar.close_time_ms)
        if quantity == ZERO:
            if not cancelled:
                return None
            event = ForcedCloseEvent(
                bar.close_time_ms,
                bar.symbol,
                reason,
                bar.close,
                slippage_multiplier,
                ZERO,
                None,
                False,
                cancelled,
                self.book.equity_usd,
            )
            self.stats.forced_close_log.append(event)
            return event
        s = self.config.effective_slippage_rate * slippage_multiplier
        side = "sell" if quantity > ZERO else "buy"
        raw = bar.close * (ONE + s) if side == "buy" else bar.close * (ONE - s)
        clamped = False
        price = raw
        if side == "buy" and raw > bar.high:
            price, clamped = bar.high, True
        elif side == "sell" and raw < bar.low:
            price, clamped = bar.low, True
        if not (bar.low <= price <= bar.high):
            raise SimulationError(f"forced close of {bar.symbol}: price {price} outside [{bar.low}, {bar.high}]")
        notional = abs(quantity) * price
        fill = Fill(
            client_order_id=f"end-{bar.close_time_ms}-{bar.symbol}",
            fill_time_ms=bar.close_time_ms,
            symbol=bar.symbol,
            side=side,
            price=price,
            quantity=abs(quantity),
            fee_usd=quantize_money(notional * self.config.effective_taker_fee_rate),
            is_maker=False,
            is_liquidation=False,
        )
        self._book_fill(fill)
        self.stats.fills += 1
        self.stats.forced_closes += 1
        if clamped:
            self.stats.clamped_fills += 1
        self.stats.fills_log.append(
            FillEvent(
                fill=fill,
                decision_time_ms=bar.close_time_ms,
                bar_open_time_ms=bar.open_time_ms,
                requested_notional_usd=notional,
                filled_notional_usd=notional,
                slippage_clamped=clamped,
                reduce_only=True,
                strategy_id="forced_close",
                bar_open_price=bar.open,
                slippage_usd=quantize_money(abs(price - bar.close) * abs(quantity)),
            )
        )
        event = ForcedCloseEvent(
            bar.close_time_ms,
            bar.symbol,
            reason,
            bar.close,
            slippage_multiplier,
            quantity,
            fill,
            clamped,
            cancelled,
            self.book.equity_usd,
        )
        self.stats.forced_close_log.append(event)
        if self.book.equity_usd <= ZERO:
            raise BankruptError(f"account bankrupt at {bar.close_time_ms}: equity {self.book.equity_usd}")
        return event

    # ---- end of data ---------------------------------------------------------------------

    def end_of_data(self, ts_ms: int) -> tuple[str, ...]:
        """Cancel every order still queued (decided on the last bar, no bar to fill it)."""
        ids = tuple(q.order.client_order_id for q in self._queue)
        self._queue.clear()
        for cid in ids:
            self.oms.cancel(cid, ts_ms, "end_of_data")
        return ids


__all__ = [
    "DEFAULT_EXECUTION_CONFIG_PATH",
    "BankruptError",
    "FillEvent",
    "ForcedCloseEvent",
    "FundingEvent",
    "LiquidationEvent",
    "LiquidationLeg",
    "MarkLookup",
    "RejectedExcess",
    "SimConfig",
    "SimStats",
    "SimulatedExchange",
    "SimulationError",
]
