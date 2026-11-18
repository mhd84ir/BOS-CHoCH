"""Risk engine: the only minter of :class:`~cts.core.types.ApprovedOrder` (plan task E-15; H.1–H.6).

Every ``evaluate`` call ends in a :class:`~cts.core.types.RiskDecision`; when
approved, the decision embeds the ``ApprovedOrder`` this engine minted and the
order's single-use nonce has been written to the injected
:class:`~cts.risk.ledger.ApprovalLedger` (one row per mint). Any exception
inside the evaluation rejects the intent and, per plan D.4, every further
intent of that bar. Reduce-only exits are always allowed (plan H.5: every
uncertainty resolves to *no new exposure*, never to *no exit*); every other
limit applies to intents that open or increase exposure.

``on_bar`` must be called once per decision bar, before the strategies, so the
engine can roll the UTC day, update the rolling peak, the realized-volatility
state and the breach flags, and tell the harness what to do about open
positions (:class:`RiskActions`: flatten everything on a daily-loss or
drawdown halt, cut positions above the halved cap while volatility is
abnormal).

Nonces and client order ids are deterministic functions of the intent hash and
a per-engine sequence number, so two runs on the same inputs are byte-identical
(plan G.2 determinism); uniqueness across restarts is guaranteed by the ledger,
which refuses a duplicate nonce and thereby fails the mint closed.

Drawdown halt semantics (docs/HYPOTHESIS.md §7 for H1; the halt-with-resume semantics
of docs/RISK_POLICY.md §3, task E-33). The halt is measured from the **reference peak**: the running
maximum of equity since the run start or since the last resume. Without a
cooldown in the policy (``config/risk/phase1.yaml``) a halt is permanent for the
rest of a backtest, exactly as before. With ``drawdown_halt_cooldown_hours`` set,
the halt records ``halt_until = halt bar close + cooldown`` and the engine resumes
at the first bar close at or after it, resetting the reference peak to the equity
at that close (nothing else is reset); the automatic resume exists only because a
backtest has no operator, and every resume's audit line says so. With
``drawdown_stop_pct`` set, a drawdown of that size from the **all-time peak**
(never reset) flattens and puts the engine in ``STOPPED``, from which there is no
resume in a backtest. Reduce-only exits pass in every state.

Phase-2 envelope (docs/HYPOTHESIS_H3.md §7, task E-45; docs/RISK_POLICY.md §8). Three
of its limits are the engine's, each inert while its key is unset (``phase1.yaml``):
the per-asset cap as a fraction of current equity (§7.2: ``position_cap_usd`` is
``min(max_position_notional_usd, fraction × equity)``), the liquidity cap per order
(§7.5: an opening intent above ``fraction × the symbol's trailing median daily quote
volume``, handed in through :attr:`MarketState.median_daily_quote_volume_usd`, is
reduced, ``reduced:liquidity_cap``; an unknown measure rejects, fail closed) and the
delisting window (§7.6: :attr:`MarketState.delisting_window` names the trigger while
the harness's monitor holds the symbol in the window; opening intents are rejected
``delisting_window:<trigger>``, reduce-only exits pass). The net-drift cap and the
correlated-exposure factor (§7.3–§7.4) live in the weights allocator, which holds the
targets they are measured against.

Same-close accounting of the leverage cap (docs/RISK_POLICY.md §2; task E-71, defect S3 of
docs/e71/defects/README.md). ``max_leverage`` is checked against the filled book, and an order
approved at a close fills at the next open, so the book does not yet hold what was approved
earlier at the same close. With ``leverage_counts_same_close_orders: true`` in the policy the
cap is evaluated on the filled book **plus every opening order already approved at this close**,
and the opening leg of a reversal is **not charged for the position that its own closing leg,
approved in full at this close, closes**. A full exit is credited to its own symbol only: for
every other symbol a position that is leaving still counts, which errs toward refusing. Unset
(every risk file a recorded run reads) the engine never writes that account and decides exactly
as before.

A flatten that lasts until the book is flat (docs/RISK_POLICY.md §2; task E-71, defect S4).
``on_bar`` asks for a flatten at the close at which a halt, a stop or a daily-loss breach
begins, and only then. The exit fills at the next open; if that bar has no volume the venue
rejects it, and nothing asks again, so the position stays open while the engine reports the
halt. With ``flatten_until_flat: true`` in the policy, :attr:`RiskActions.flatten_outstanding`
is set at every later close at which the breach still holds and the book is not flat, and the
harness sends a reduce-only exit for each open position that has no order waiting (an exit
that is still queued behind a gap in a symbol's bars is not doubled). It only ever adds exits.
Unset, the flag is never set.

The volatility state fed by the warm-up (docs/RISK_POLICY.md §2; task E-71, defect S2). The
abnormal-volatility limit needs 24 bars of returns and 720 values of their volatility. The
harnesses call the engine for in-window bars only, so a run begins with that state empty and the
limit cannot act in its first 744 in-window bars. With ``volatility_state_from_warmup: true`` in
the policy the harnesses hand each warm-up close to :meth:`RiskEngine.observe_warmup`, which
updates the volatility state and nothing else, so the limit is warm at the first in-window close
when the warm-up is at least 744 bars long. Unset, the method is never called and refuses a call.

Exits decided after an exception (docs/RISK_POLICY.md §2, §4 and §5; task E-71, defect S14). An
exception inside ``evaluate`` rejects that intent and every further intent of the same close, a
reduce-only exit included, although an exit returns before any exposure limit is read. With
``exits_decided_after_exception: true`` in the policy a reduce-only intent that arrives after the
exception is evaluated as any exit is: approved when it reduces a position on the right side,
rejected with its own exception when it raises. An intent that opens or increases exposure is
rejected as before. It only ever adds exits. Unset, the engine decides exactly as before.
"""

from __future__ import annotations

import hashlib
import math
from collections import deque
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Final, Protocol

from cts.core.time import day_of
from cts.core.types import ZERO, ApprovedOrder, Bar, OrderIntent, Position, RiskDecision
from cts.data.symbol_registry import UnknownSymbolError
from cts.risk.audit import AuditLog
from cts.risk.ledger import ApprovalLedger, LedgerError
from cts.risk.policy import RiskPolicy

TWO: Final[Decimal] = Decimal(2)


class PortfolioView(Protocol):
    """What the engine needs from the book (``cts.execution.book.PortfolioState`` satisfies it)."""

    @property
    def initial_equity_usd(self) -> Decimal: ...

    @property
    def equity_usd(self) -> Decimal: ...

    @property
    def positions(self) -> Mapping[str, Position]: ...

    def position(self, symbol: str) -> Position: ...

    def gross_notional_usd(self) -> Decimal: ...


@dataclass(frozen=True, slots=True)
class MarketState:
    """The engine's view of the market at a decision instant (built by the harness or the paper runner)."""

    bar: Bar
    now_ms: int
    mark_price: Decimal | None = None
    last_funding_rate: Decimal | None = None
    last_funding_time_ms: int | None = None
    #: §7.5 (E-45): the symbol's trailing-30-day median daily quote volume as of d − 1 (the universe measure),
    #: ``None`` when the harness has none or the liquidity cap is not in force
    median_daily_quote_volume_usd: Decimal | None = None
    #: §7.6 (E-45): the trigger that holds the symbol in the delisting window (``missing_settlement``,
    #: ``zero_volume`` or ``stale_bar``), ``None`` outside the window or when the window is not in force
    delisting_window: str | None = None

    def __post_init__(self) -> None:
        if self.now_ms < self.bar.close_time_ms:
            raise ValueError("now_ms cannot precede the close of the decision bar")
        if self.median_daily_quote_volume_usd is not None and self.median_daily_quote_volume_usd < ZERO:
            raise ValueError("median_daily_quote_volume_usd cannot be negative")


@dataclass(frozen=True, slots=True)
class RiskActions:
    """What ``on_bar`` asks the owner of the positions to do (reduce-only intents go back through ``evaluate``)."""

    flatten_all: bool = False
    position_cap_usd: Mapping[str, Decimal] = field(default_factory=dict)
    reasons: tuple[str, ...] = ()
    halted: bool = False
    new_exposure_blocked: bool = False
    stopped: bool = False
    resumed: bool = False
    #: only with ``flatten_until_flat``: a flatten asked at an earlier close has left a position open. The owner of
    #: the positions asks again for each one that has no order waiting (module docstring)
    flatten_outstanding: bool = False


def _rejected(intent: OrderIntent, reasons: tuple[str, ...]) -> RiskDecision:
    return RiskDecision(intent=intent, approved=False, approved_notional_usd=ZERO, reasons=reasons, approved_order=None)


class RiskEngine:
    def __init__(
        self,
        policy: RiskPolicy,
        ledger: ApprovalLedger,
        audit: AuditLog | None = None,
        *,
        session_id: str = "",
        git_sha: str = "",
    ) -> None:
        self.policy = policy
        self.ledger = ledger
        self.audit = audit
        self.session_id = session_id
        self.git_sha = git_sha
        # start-of-day equity, rolling peak, loss streak, breach flags, volatility-scaling state (plan D.2)
        self._day: str | None = None
        self._sod_equity: Decimal | None = None
        self._last_equity: Decimal | None = None
        self._peak_equity: Decimal | None = None
        self._loss_streak = 0
        self._daily_loss_breached = False
        self._halted = False
        self._halt_reason = ""
        # halt-with-resume and permanent stop (docs/RISK_POLICY.md §3): inert when the policy sets no cooldown / stop
        self._halt_until_ms: int | None = None
        self._all_time_peak: Decimal | None = None
        self._stopped = False
        self._stop_reason = ""
        self._halts = 0
        self._resumes = 0
        self._closes: dict[str, deque[Decimal]] = {}
        self._rv_history: dict[str, deque[float]] = {}
        self._vol_multiple: dict[str, float | None] = {}
        self._vol_active: dict[str, bool] = {}
        self._vol_clear_count: dict[str, int] = {}
        self._last_bar_close_ms: dict[str, int] = {}
        self._seq = 0
        self._mints = 0
        self._exception_bar_ms: int | None = None
        self._evaluations = 0
        # same-close accounting of the leverage cap (module docstring): never written unless the policy sets its key
        self._same_close_ms: int | None = None
        self._same_close_open_usd = ZERO
        self._same_close_exits: dict[str, Decimal] = {}

    # ---- introspection ----------------------------------------------------------------

    @property
    def halted(self) -> bool:
        return self._halted

    @property
    def halt_reason(self) -> str:
        return self._halt_reason

    @property
    def halt_until_ms(self) -> int | None:
        """End of the current cooldown (resumable halt only); ``None`` when not halted or when the halt is permanent."""
        return self._halt_until_ms

    @property
    def stopped(self) -> bool:
        """``STOPPED`` (RISK_POLICY.md §3): the all-time drawdown reached ``drawdown_stop_pct``; no backtest resume."""
        return self._stopped

    @property
    def stop_reason(self) -> str:
        return self._stop_reason

    @property
    def halts(self) -> int:
        """Drawdown halts triggered so far (1 at most without a cooldown)."""
        return self._halts

    @property
    def resumes(self) -> int:
        return self._resumes

    @property
    def daily_loss_breached(self) -> bool:
        return self._daily_loss_breached

    @property
    def peak_equity(self) -> Decimal | None:
        """The reference peak of the drawdown halt: running maximum since the run start or the last resume."""
        return self._peak_equity

    @property
    def all_time_peak_equity(self) -> Decimal | None:
        """Running maximum of equity since the run start; never reset (the stop's reference)."""
        return self._all_time_peak

    @property
    def start_of_day_equity(self) -> Decimal | None:
        return self._sod_equity

    @property
    def loss_streak(self) -> int:
        return self._loss_streak

    @property
    def mints(self) -> int:
        return self._mints

    @property
    def evaluations(self) -> int:
        return self._evaluations

    def vol_multiple(self, symbol: str) -> float | None:
        return self._vol_multiple.get(symbol)

    def vol_limit_active(self, symbol: str) -> bool:
        return self._vol_active.get(symbol, False)

    def vol_limit_warm(self, symbol: str) -> bool:
        if self.policy.realized_vol_baseline is not None:
            return symbol in self._vol_multiple and self._vol_multiple[symbol] is not None
        hist = self._rv_history.get(symbol)
        return hist is not None and len(hist) >= self.policy.vol_baseline_window_bars

    def position_cap_usd(self, symbol: str, equity_usd: Decimal | None = None) -> Decimal:
        """The per-asset cap in force for ``symbol``: the policy's cap (§7.2 fraction of ``equity_usd`` when set),
        halved while the symbol's abnormal-volatility limit is active."""
        cap = self.policy.position_cap_usd(equity_usd)
        return cap / TWO if self._vol_active.get(symbol, False) else cap

    # ---- per-bar state update ---------------------------------------------------------

    def on_bar(self, book: PortfolioView, market: MarketState) -> RiskActions:
        return self._on_close(book, market.now_ms, (market.bar,))

    def on_close(self, book: PortfolioView, now_ms: int, bars: Sequence[Bar]) -> RiskActions:
        """The per-close update of a symbol set (task E-43): once per close on the portfolio equity.

        ``bars`` are the bars of every symbol that closed at this instant (one per symbol, all with the same
        ``close_time_ms``, at or before ``now_ms``); the UTC-day roll, the peaks, the daily-loss and drawdown
        checks run **once** on ``book.equity_usd``, then the realized-volatility state of every bar's symbol
        is updated and a halved cap is reported for each symbol whose limit is active. With one bar this is
        exactly :meth:`on_bar` (same state transitions, same audit line).
        """
        if not bars:
            raise ValueError("on_close needs at least one bar")
        ordered = tuple(sorted(bars, key=lambda b: b.symbol))
        symbols = [b.symbol for b in ordered]
        if len(set(symbols)) != len(symbols):
            raise ValueError("on_close takes at most one bar per symbol")
        closes = {b.close_time_ms for b in ordered}
        if len(closes) != 1:
            raise ValueError("every bar of a close must have the same close_time_ms")
        if now_ms < ordered[0].close_time_ms:
            raise ValueError("now_ms cannot precede the close of the decision bars")
        return self._on_close(book, now_ms, ordered)

    def observe_warmup(self, bars: Sequence[Bar]) -> None:
        """Feed the bars of a close *before* the run's window to the abnormal-volatility state, and to nothing else
        (only with ``volatility_state_from_warmup``; module docstring). No day rolls, no peak moves, no breach is
        checked, nothing is audited and no action is returned: a warm-up bar is history, and the run begins at its
        first in-window close with the limit already warm."""
        if not self.policy.warms_volatility:
            raise ValueError("this policy does not feed the volatility state from the warm-up")
        for bar in sorted(bars, key=lambda b: b.symbol):
            last = self._last_bar_close_ms.get(bar.symbol)
            if last is not None and bar.close_time_ms <= last:
                raise ValueError(f"bars of {bar.symbol} must arrive in order ({bar.close_time_ms} after {last})")
            self._last_bar_close_ms[bar.symbol] = bar.close_time_ms
            self._update_volatility(bar)

    def _on_close(self, book: PortfolioView, now_ms: int, bars: tuple[Bar, ...]) -> RiskActions:
        for bar in bars:
            last = self._last_bar_close_ms.get(bar.symbol)
            if last is not None and bar.close_time_ms <= last:
                raise ValueError(f"bars of {bar.symbol} must arrive in order ({bar.close_time_ms} after {last})")
            self._last_bar_close_ms[bar.symbol] = bar.close_time_ms
        close_ms = bars[0].close_time_ms
        equity = book.equity_usd
        reasons: list[str] = []
        flatten = False

        # UTC day roll: start-of-day equity is the equity at the end of the previous day
        day = day_of(close_ms)
        if day != self._day:
            if self._day is not None and self._sod_equity is not None and self._last_equity is not None:
                self._loss_streak = self._loss_streak + 1 if self._last_equity < self._sod_equity else 0
            self._sod_equity = self._last_equity if self._last_equity is not None else equity
            self._daily_loss_breached = False
            self._day = day

        # all-time peak and the permanent stop (docs/RISK_POLICY.md §3; inert without drawdown_stop_pct)
        self._all_time_peak = equity if self._all_time_peak is None else max(self._all_time_peak, equity)
        stop_fraction = self.policy.drawdown_stop_fraction
        resume: dict[str, object] | None = None
        if not self._stopped and stop_fraction is not None and self._all_time_peak > ZERO:
            all_time_drawdown = (self._all_time_peak - equity) / self._all_time_peak
            if all_time_drawdown >= stop_fraction:
                self._stopped = True
                self._stop_reason = f"drawdown_stop:{all_time_drawdown:.4f}"
                self._halt_until_ms = None
                reasons.append(self._stop_reason)
                flatten = True

        # resumable halt: at the first bar close at or after halt_until the engine resumes and the reference
        # peak is reset to the equity at that close (otherwise it would re-halt at once); nothing else is reset
        if self._halted and not self._stopped and self._halt_until_ms is not None:
            if close_ms >= self._halt_until_ms:
                resume = {
                    "halt_reason": self._halt_reason,
                    "halt_until_ms": self._halt_until_ms,
                    "reference_peak_reset_to_usd": str(equity),
                    "previous_reference_peak_usd": None if self._peak_equity is None else str(self._peak_equity),
                    "automatic_backtest_resume": True,
                    "note": "the cooldown resume is automatic only in a backtest, which has no operator; "
                    "paper/live resume after operator review (plan H.5, docs/RISK_POLICY.md §3)",
                }
                self._halted = False
                self._halt_reason = ""
                self._halt_until_ms = None
                self._peak_equity = equity
                self._resumes += 1
                reasons.append("drawdown_halt_resumed")

        # reference peak and drawdown halt (permanent without a cooldown: HALTED until an operator resumes,
        # never in a backtest; with a cooldown: HALTED until halt_until, then the automatic resume above)
        self._peak_equity = equity if self._peak_equity is None else max(self._peak_equity, equity)
        if not self._halted and not self._stopped and self._peak_equity > ZERO:
            drawdown = (self._peak_equity - equity) / self._peak_equity
            if drawdown >= self.policy.drawdown_halt_fraction:
                self._halted = True
                self._halt_reason = f"drawdown_halt:{drawdown:.4f}"
                self._halts += 1
                cooldown = self.policy.drawdown_halt_cooldown_ms
                self._halt_until_ms = None if cooldown is None else close_ms + cooldown
                reasons.append(self._halt_reason)
                flatten = True

        # daily loss: no new exposure until the next UTC day; positions are flattened (plan H.5, backtest rule)
        if not self._daily_loss_breached and self._sod_equity is not None and self._sod_equity > ZERO:
            daily = (equity - self._sod_equity) / self._sod_equity
            if daily <= -self.policy.max_daily_loss_fraction:
                self._daily_loss_breached = True
                reasons.append(f"daily_loss_limit:{daily:.4f}")
                flatten = True

        # abnormal volatility: trailing realized vol over its (causal) baseline, per symbol
        caps: dict[str, Decimal] = {}
        for bar in bars:
            self._update_volatility(bar)
            if self._vol_active.get(bar.symbol, False):
                caps[bar.symbol] = self.position_cap_usd(bar.symbol, equity)
                reasons.append(f"abnormal_volatility:{self._vol_multiple.get(bar.symbol) or 0:.3f}")

        self._last_equity = equity
        # a flatten of an earlier close that did not fill (a bar without volume): the breach still holds, so the
        # position has no business being open. Never set unless the policy sets flatten_until_flat
        outstanding = (
            self.policy.reasks_flatten
            and not flatten
            and (self._halted or self._stopped or self._daily_loss_breached)
            and any(not position.is_flat for position in book.positions.values())
        )
        actions = RiskActions(
            flatten_all=flatten,
            position_cap_usd=caps,
            reasons=tuple(reasons),
            halted=self._halted,
            new_exposure_blocked=self._halted or self._stopped or self._daily_loss_breached or bool(caps),
            stopped=self._stopped,
            resumed=resume is not None,
            flatten_outstanding=outstanding,
        )
        if self.audit is not None and reasons:
            record: dict[str, object] = {
                "kind": "risk_action",
                "ts_ms": now_ms,
                "session_id": self.session_id,
                "git_sha": self.git_sha,
                "flatten_all": flatten,
                "position_cap_usd": {k: str(v) for k, v in caps.items()},
                "reasons": list(reasons),
            }
            if len(bars) == 1:
                record["symbol"] = bars[0].symbol
                record["state"] = self._state_snapshot(book, bars[0].symbol)
            else:
                record["symbols"] = [b.symbol for b in bars]
                record["state"] = self._set_snapshot(book, [b.symbol for b in bars])
            if resume is not None:
                record["resume"] = resume
            self.audit.append(record)
        return actions

    def _update_volatility(self, bar: Bar) -> None:
        p = self.policy
        closes = self._closes.setdefault(bar.symbol, deque(maxlen=p.vol_window_bars + 1))
        closes.append(bar.close)
        history = self._rv_history.setdefault(bar.symbol, deque(maxlen=p.vol_baseline_window_bars))
        multiple: float | None = None
        if len(closes) == p.vol_window_bars + 1:
            values = [float(c) for c in closes]
            returns = [math.log(b / a) for a, b in zip(values, values[1:], strict=False)]
            mean = sum(returns) / len(returns)
            rv = math.sqrt(sum((r - mean) ** 2 for r in returns) / (len(returns) - 1))
            if p.realized_vol_baseline is not None:
                baseline = float(p.realized_vol_baseline)
            elif len(history) >= p.vol_baseline_window_bars:
                baseline = sum(history) / len(history)
            else:
                baseline = 0.0
            history.append(rv)
            if baseline > 0.0:
                multiple = rv / baseline
        self._vol_multiple[bar.symbol] = multiple
        active = self._vol_active.get(bar.symbol, False)
        if multiple is None:
            return
        if multiple >= float(p.max_realized_vol_multiple):
            self._vol_active[bar.symbol] = True
            self._vol_clear_count[bar.symbol] = 0
        elif active:
            if multiple < float(p.vol_clear_multiple):
                count = self._vol_clear_count.get(bar.symbol, 0) + 1
                self._vol_clear_count[bar.symbol] = count
                if count >= p.vol_clear_bars:
                    self._vol_active[bar.symbol] = False
                    self._vol_clear_count[bar.symbol] = 0
            else:
                self._vol_clear_count[bar.symbol] = 0

    # ---- evaluate ---------------------------------------------------------------------

    def evaluate(self, intent: OrderIntent, book: PortfolioView, market: MarketState) -> RiskDecision:
        self._evaluations += 1
        decision: RiskDecision
        if not isinstance(intent, OrderIntent):
            raise TypeError("evaluate() takes an OrderIntent (plan H.2 type layer)")
        try:
            # after an exception of this close nothing more is approved at it; only with
            # exits_decided_after_exception (module docstring) a reduce-only exit is still evaluated
            if self._exception_bar_ms == market.now_ms and not (
                intent.reduce_only and self.policy.decides_exits_after_exception
            ):
                decision = _rejected(intent, ("risk_engine_exception_this_bar",))
            else:
                decision = self._evaluate(intent, book, market)
        except Exception as exc:  # fail closed (plan D.4, H.5): reject, remember the bar, continue
            self._exception_bar_ms = market.now_ms
            decision = _rejected(intent, (f"exception:{type(exc).__name__}:{exc}",))
        self._audit_decision(intent, decision, book, market)
        return decision

    def _evaluate(self, intent: OrderIntent, book: PortfolioView, market: MarketState) -> RiskDecision:
        p = self.policy
        bar = market.bar
        if p.same_close_leverage and self._same_close_ms != market.now_ms:
            # a new close: the same-close account of the leverage cap starts afresh
            self._same_close_ms = market.now_ms
            self._same_close_open_usd = ZERO
            self._same_close_exits = {}
        if bar.symbol != intent.symbol:
            return _rejected(intent, ("market_state_symbol_mismatch",))
        if intent.decision_time_ms > market.now_ms:
            return _rejected(intent, ("decision_time_in_future",))
        try:
            record = p.registry.get(intent.symbol)
        except UnknownSymbolError:
            return _rejected(intent, ("unknown_symbol",))
        if not record.permits_intent(market.now_ms, reduce_only=intent.reduce_only):
            why = "symbol_delisted" if record.is_delisted_at(market.now_ms) else "symbol_not_listed_yet"
            return _rejected(intent, (why,))

        position = book.position(intent.symbol)
        price = bar.close
        reasons: list[str] = []

        if intent.reduce_only:
            # Exits are never blocked (plan H.5: every uncertainty resolves to *no new exposure*, never to
            # *no exit*): a reduce-only intent deliberately bypasses min_order_notional_usd and every
            # exposure limit below; it only has to reduce an existing position on the right side, and is
            # capped at that position's notional. The exchange's own minimum notional is enforced by the
            # adapter from E-28 on (docs/RISK_POLICY.md).
            if position.is_flat:
                return _rejected(intent, ("reduce_only_without_position",))
            reducing_side = "sell" if position.quantity > ZERO else "buy"
            if intent.side != reducing_side:
                return _rejected(intent, ("reduce_only_wrong_side",))
            position_notional = abs(position.quantity) * price
            approved = min(intent.notional_usd, position_notional)
            if approved < intent.notional_usd:
                reasons.append("reduced:position_notional")
            if approved <= ZERO:
                return _rejected(intent, ("reduce_only_zero_notional",))
            exit_decision = self._mint(intent, approved, market, tuple(reasons))
            if p.same_close_leverage and exit_decision.approved and approved >= position_notional:
                # the whole position of this symbol leaves at this close: a reversal's opening leg may count on it
                self._same_close_exits[intent.symbol] = position_notional
            return exit_decision

        # ---- opening or increasing exposure: every limit applies ----
        if intent.order_type != "market":
            # E-71 (S18): nothing after the engine reads the order type, so a limit order would fill as a market
            # order beyond its limit. An opening intent of a type that is not executed is refused; a reduce-only one
            # returned above and goes out as the market exit it is executed as (exits are never blocked, §4).
            return _rejected(intent, ("order_type_not_executed",))
        if self._stopped:
            return _rejected(intent, (f"stopped:{self._stop_reason}",))
        if self._halted:
            return _rejected(intent, (f"halted:{self._halt_reason}",))
        if self._daily_loss_breached:
            return _rejected(intent, ("daily_loss_limit",))
        if self._vol_active.get(intent.symbol, False):
            return _rejected(intent, ("abnormal_volatility",))
        if market.now_ms - bar.close_time_ms > p.stale_after_ms:
            return _rejected(intent, ("stale_bar",))
        if not bar.is_ok:
            return _rejected(intent, (f"bar_flagged:{bar.quality_flag}",))
        if market.mark_price is None:
            return _rejected(intent, ("mark_price_unknown",))
        if market.last_funding_rate is None:
            return _rejected(intent, ("funding_rate_unknown",))
        rate = market.last_funding_rate
        if intent.side == "buy" and rate > p.max_funding_rate_abs:
            return _rejected(intent, (f"funding_rate_too_high_for_long:{rate}",))
        if intent.side == "sell" and rate < -p.max_funding_rate_abs:
            return _rejected(intent, (f"funding_rate_too_negative_for_short:{rate}",))
        if intent.notional_usd < p.min_order_notional_usd:
            return _rejected(intent, ("below_min_order_notional",))
        if intent.notional_usd > p.max_order_notional_usd:
            return _rejected(intent, ("above_max_order_notional",))
        if market.delisting_window is not None:  # §7.6: no opening or increasing intent inside the window
            return _rejected(intent, (f"delisting_window:{market.delisting_window}",))

        approved = intent.notional_usd
        liquidity_fraction = p.liquidity_cap_fraction
        if liquidity_fraction is not None:  # §7.5: an order may not be a visible share of a day's trading
            measure = market.median_daily_quote_volume_usd
            if measure is None:
                return _rejected(intent, ("liquidity_measure_unknown",))
            liquidity_cap = liquidity_fraction * measure
            if liquidity_cap <= ZERO:
                return _rejected(intent, ("liquidity_cap_zero",))
            if approved > liquidity_cap:
                approved = liquidity_cap
                reasons.append("reduced:liquidity_cap")

        equity = book.equity_usd
        same_direction = (intent.side == "buy" and position.quantity > ZERO) or (
            intent.side == "sell" and position.quantity < ZERO
        )
        current_same = abs(position.quantity) * price if same_direction else ZERO
        headroom = self.position_cap_usd(intent.symbol, equity) - current_same
        if headroom <= ZERO:
            return _rejected(intent, ("position_limit",))
        if approved > headroom:
            approved = headroom
            reasons.append("reduced:position_limit")

        if equity <= ZERO:
            return _rejected(intent, ("non_positive_equity",))
        gross = book.gross_notional_usd()
        if p.same_close_leverage:
            # the book as it will be once the orders already approved at this close have filled: their openings
            # count, and a position of this symbol that its own closing leg closes in full no longer does
            gross += self._same_close_open_usd
            if not same_direction and not position.is_flat and intent.symbol in self._same_close_exits:
                gross -= abs(position.quantity) * price
        leverage_headroom = p.max_leverage * equity - gross
        if leverage_headroom <= ZERO:
            return _rejected(intent, ("leverage_limit",))
        if approved > leverage_headroom:
            approved = leverage_headroom
            reasons.append("reduced:leverage_limit")

        if approved < p.min_order_notional_usd:
            return _rejected(intent, (*reasons, "reduced_below_min_order_notional"))
        decision = self._mint(intent, approved, market, tuple(reasons))
        if p.same_close_leverage and decision.approved:
            self._same_close_open_usd += approved
        return decision

    def _mint(
        self, intent: OrderIntent, approved: Decimal, market: MarketState, reasons: tuple[str, ...]
    ) -> RiskDecision:
        """The only place in ``cts`` that constructs an ``ApprovedOrder``; records the nonce first."""
        self._seq += 1
        intent_hash = intent.intent_hash()
        nonce = hashlib.sha256(f"{intent_hash}:{self._seq}".encode("ascii")).hexdigest()
        client_order_id = f"cts-{self._seq:08d}-{intent_hash[:12]}"
        try:
            self.ledger.record(nonce, intent_hash, market.now_ms)
        except LedgerError as exc:
            return _rejected(intent, (f"ledger_refused:{exc}",))
        order = ApprovedOrder(
            client_order_id=client_order_id,
            intent=intent,
            notional_usd=approved,
            nonce=nonce,
            issued_at_ms=market.now_ms,
        )
        self._mints += 1
        return RiskDecision(
            intent=intent, approved=True, approved_notional_usd=approved, reasons=reasons, approved_order=order
        )

    # ---- audit ------------------------------------------------------------------------

    def _state_snapshot(self, book: PortfolioView, symbol: str) -> dict[str, object]:
        state = self._decision_state(book, symbol)
        if self.policy.same_close_leverage:  # after this decision; absent from every audit line without the key
            state["same_close_open_usd"] = str(self._same_close_open_usd)
            state["same_close_exits"] = sorted(self._same_close_exits)
        return state

    def _decision_state(self, book: PortfolioView, symbol: str) -> dict[str, object]:
        pos = book.position(symbol)
        peak = self._peak_equity
        all_time = self._all_time_peak
        equity = book.equity_usd
        return {
            "equity_usd": str(equity),
            "start_of_day_equity_usd": None if self._sod_equity is None else str(self._sod_equity),
            "peak_equity_usd": None if peak is None else str(peak),
            "drawdown": None if peak is None or peak <= ZERO else str((peak - equity) / peak),
            "all_time_peak_equity_usd": None if all_time is None else str(all_time),
            "all_time_drawdown": None if all_time is None or all_time <= ZERO else str((all_time - equity) / all_time),
            "gross_notional_usd": str(book.gross_notional_usd()),
            "position_quantity": str(pos.quantity),
            "halted": self._halted,
            "halt_until_ms": self._halt_until_ms,
            "stopped": self._stopped,
            "halts": self._halts,
            "resumes": self._resumes,
            "daily_loss_breached": self._daily_loss_breached,
            "loss_streak": self._loss_streak,
            "vol_multiple": self._vol_multiple.get(symbol),
            "vol_limit_active": self._vol_active.get(symbol, False),
            "vol_limit_warm": self.vol_limit_warm(symbol),
            "position_cap_usd": str(self.position_cap_usd(symbol, equity)),
        }

    def _set_snapshot(self, book: PortfolioView, symbols: Sequence[str]) -> dict[str, object]:
        """The portfolio-level fields once, the per-symbol volatility fields keyed by symbol (symbol-set runs)."""
        peak = self._peak_equity
        all_time = self._all_time_peak
        equity = book.equity_usd
        return {
            "equity_usd": str(equity),
            "start_of_day_equity_usd": None if self._sod_equity is None else str(self._sod_equity),
            "peak_equity_usd": None if peak is None else str(peak),
            "drawdown": None if peak is None or peak <= ZERO else str((peak - equity) / peak),
            "all_time_peak_equity_usd": None if all_time is None else str(all_time),
            "all_time_drawdown": None if all_time is None or all_time <= ZERO else str((all_time - equity) / all_time),
            "gross_notional_usd": str(book.gross_notional_usd()),
            "halted": self._halted,
            "halt_until_ms": self._halt_until_ms,
            "stopped": self._stopped,
            "halts": self._halts,
            "resumes": self._resumes,
            "daily_loss_breached": self._daily_loss_breached,
            "loss_streak": self._loss_streak,
            "per_symbol": {
                s: {
                    "position_quantity": str(book.position(s).quantity),
                    "vol_multiple": self._vol_multiple.get(s),
                    "vol_limit_active": self._vol_active.get(s, False),
                    "vol_limit_warm": self.vol_limit_warm(s),
                    "position_cap_usd": str(self.position_cap_usd(s, equity)),
                }
                for s in symbols
            },
        }

    def _audit_decision(
        self, intent: OrderIntent, decision: RiskDecision, book: PortfolioView, market: MarketState
    ) -> None:
        if self.audit is None:
            return
        order = decision.approved_order
        try:
            state = self._state_snapshot(book, intent.symbol)
        except Exception as exc:  # the audit line must still be written
            state = {"error": f"{type(exc).__name__}:{exc}"}
        self.audit.append(
            {
                "kind": "decision",
                "ts_ms": market.now_ms,
                "seq": self._evaluations,
                "session_id": self.session_id,
                "git_sha": self.git_sha,
                "intent": {
                    "decision_time_ms": intent.decision_time_ms,
                    "symbol": intent.symbol,
                    "strategy_id": intent.strategy_id,
                    "side": intent.side,
                    "notional_usd": str(intent.notional_usd),
                    "reduce_only": intent.reduce_only,
                    "order_type": intent.order_type,
                    "limit_price": None if intent.limit_price is None else str(intent.limit_price),
                    "intent_hash": intent.intent_hash(),
                },
                "decision": {
                    "approved": decision.approved,
                    "approved_notional_usd": str(decision.approved_notional_usd),
                    "reasons": list(decision.reasons),
                    "client_order_id": None if order is None else order.client_order_id,
                    "nonce": None if order is None else order.nonce,
                },
                "limits": self.policy.snapshot(),
                "market": {
                    "bar_close_time_ms": market.bar.close_time_ms,
                    "close": str(market.bar.close),
                    "quality_flag": market.bar.quality_flag,
                    "mark_price": None if market.mark_price is None else str(market.mark_price),
                    "last_funding_rate": None if market.last_funding_rate is None else str(market.last_funding_rate),
                    "median_daily_quote_volume_usd": None
                    if market.median_daily_quote_volume_usd is None
                    else str(market.median_daily_quote_volume_usd),
                    "delisting_window": market.delisting_window,
                },
                "state": state,
            }
        )

    # ---- checkpointing ----------------------------------------------------------------

    def state_dict(self) -> dict[str, object]:
        state = self._state_dict()
        if self.policy.same_close_leverage:  # a key of its own, and only then: every other state file is unchanged
            state["same_close"] = {
                "ms": self._same_close_ms,
                "open_usd": str(self._same_close_open_usd),
                "exits": {s: str(v) for s, v in self._same_close_exits.items()},
            }
        return state

    def _state_dict(self) -> dict[str, object]:
        return {
            "day": self._day,
            "start_of_day_equity": None if self._sod_equity is None else str(self._sod_equity),
            "last_equity": None if self._last_equity is None else str(self._last_equity),
            "peak_equity": None if self._peak_equity is None else str(self._peak_equity),
            "loss_streak": self._loss_streak,
            "daily_loss_breached": self._daily_loss_breached,
            "halted": self._halted,
            "halt_reason": self._halt_reason,
            "halt_until_ms": self._halt_until_ms,
            "all_time_peak": None if self._all_time_peak is None else str(self._all_time_peak),
            "stopped": self._stopped,
            "stop_reason": self._stop_reason,
            "halts": self._halts,
            "resumes": self._resumes,
            "closes": {s: [str(c) for c in d] for s, d in self._closes.items()},
            "rv_history": {s: list(d) for s, d in self._rv_history.items()},
            "vol_multiple": dict(self._vol_multiple),
            "vol_active": dict(self._vol_active),
            "vol_clear_count": dict(self._vol_clear_count),
            "last_bar_close_ms": dict(self._last_bar_close_ms),
            "seq": self._seq,
            "mints": self._mints,
            "exception_bar_ms": self._exception_bar_ms,
            "evaluations": self._evaluations,
            "policy_hash": self.policy.policy_hash,
        }

    def load_state(self, state: Mapping[str, object]) -> None:
        if state.get("policy_hash") not in (None, self.policy.policy_hash):
            raise ValueError("risk state was saved under a different policy")
        p = self.policy

        def dec(key: str) -> Decimal | None:
            v = state.get(key)
            return None if v is None else Decimal(str(v))

        def integer(key: str, default: int = 0) -> int:
            v = state.get(key, default)
            if isinstance(v, bool) or not isinstance(v, int):
                raise ValueError(f"{key} must be an int")
            return v

        day = state.get("day")
        self._day = None if day is None else str(day)
        self._sod_equity = dec("start_of_day_equity")
        self._last_equity = dec("last_equity")
        self._peak_equity = dec("peak_equity")
        self._loss_streak = integer("loss_streak")
        self._daily_loss_breached = bool(state.get("daily_loss_breached", False))
        self._halted = bool(state.get("halted", False))
        self._halt_reason = str(state.get("halt_reason", ""))
        halt_until = state.get("halt_until_ms")
        self._halt_until_ms = None if halt_until is None else int(str(halt_until))
        self._all_time_peak = dec("all_time_peak")
        self._stopped = bool(state.get("stopped", False))
        self._stop_reason = str(state.get("stop_reason", ""))
        self._halts = integer("halts")
        self._resumes = integer("resumes")
        closes = state.get("closes", {})
        rv = state.get("rv_history", {})
        if not isinstance(closes, dict) or not isinstance(rv, dict):
            raise ValueError("closes and rv_history must be mappings")
        self._closes = {s: deque((Decimal(str(c)) for c in v), maxlen=p.vol_window_bars + 1) for s, v in closes.items()}
        self._rv_history = {s: deque((float(x) for x in v), maxlen=p.vol_baseline_window_bars) for s, v in rv.items()}
        vm = state.get("vol_multiple", {})
        va = state.get("vol_active", {})
        vc = state.get("vol_clear_count", {})
        lb = state.get("last_bar_close_ms", {})
        if not all(isinstance(x, dict) for x in (vm, va, vc, lb)):
            raise ValueError("volatility state must be mappings")
        assert isinstance(vm, dict) and isinstance(va, dict) and isinstance(vc, dict) and isinstance(lb, dict)
        self._vol_multiple = {str(s): (None if v is None else float(v)) for s, v in vm.items()}
        self._vol_active = {str(s): bool(v) for s, v in va.items()}
        self._vol_clear_count = {str(s): int(v) for s, v in vc.items()}
        self._last_bar_close_ms = {str(s): int(v) for s, v in lb.items()}
        self._seq = integer("seq")
        self._mints = integer("mints")
        exc_bar = state.get("exception_bar_ms")
        self._exception_bar_ms = None if exc_bar is None else int(str(exc_bar))
        self._evaluations = integer("evaluations")
        same_close = state.get("same_close")
        if same_close is not None:
            exits = same_close.get("exits", {}) if isinstance(same_close, Mapping) else None
            if not isinstance(same_close, Mapping) or not isinstance(exits, Mapping):
                raise ValueError("same_close must be a mapping with a mapping of exits")
            close_ms = same_close.get("ms")
            self._same_close_ms = None if close_ms is None else int(str(close_ms))
            self._same_close_open_usd = Decimal(str(same_close.get("open_usd", "0")))
            self._same_close_exits = {str(s): Decimal(str(v)) for s, v in exits.items()}


__all__ = ["MarketState", "PortfolioView", "RiskActions", "RiskEngine"]
