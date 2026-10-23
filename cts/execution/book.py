"""Position and cash accounting for linear (USDT-margined) perpetuals (plan task E-16, G.1 "Cash flows").

``PortfolioState`` holds cash, one signed position per symbol with a
volume-weighted entry price, realized PnL, fees and funding, and values the
open positions at the last mark it was given. Opening a futures position moves
no cash; cash changes only through realized PnL on reducing fills, fees and
funding (all immediate). Therefore, by construction::

    cash   = initial + realized − fees − funding
    equity = cash + unrealized
    equity − initial = realized + unrealized − fees − funding      (plan G.2 "PnL identity")

:meth:`PortfolioState.assert_identity` recomputes both sides from the per-fill
records every bar and raises :class:`AccountingError` beyond 1e-9; the harness
calls it on every bar and the property test in ``tests/test_book.py`` on random
fill sequences.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, Decimal
from typing import Final

from cts.core.types import ZERO, Fill, Position

MONEY: Final[Decimal] = Decimal("0.00000001")
IDENTITY_TOLERANCE: Final[Decimal] = Decimal("1e-9")


class AccountingError(RuntimeError):
    """The books do not balance (a bookkeeping bug, never a market event)."""


def quantize_money(value: Decimal) -> Decimal:
    return value.quantize(MONEY, rounding=ROUND_HALF_EVEN)


@dataclass(slots=True)
class _Pos:
    quantity: Decimal = ZERO
    entry_price: Decimal = ZERO
    realized_usd: Decimal = ZERO
    fees_usd: Decimal = ZERO
    funding_paid_usd: Decimal = ZERO
    mark_price: Decimal | None = None
    updated_ms: int = 0
    opened_ms: int | None = None

    def unrealized(self) -> Decimal:
        if self.quantity == ZERO or self.mark_price is None:
            return ZERO
        return self.quantity * (self.mark_price - self.entry_price)

    def snapshot(self, symbol: str) -> Position:
        return Position(
            symbol=symbol,
            quantity=self.quantity,
            entry_price=self.entry_price if self.quantity != ZERO else ZERO,
            realized_pnl_usd=self.realized_usd,
            unrealized_pnl_usd=self.unrealized(),
            funding_paid_usd=self.funding_paid_usd,
            updated_ms=self.updated_ms,
        )


@dataclass(frozen=True, slots=True)
class SymbolTotals:
    """What one symbol contributed to the book so far (symbol-set attribution, E-43)."""

    symbol: str
    quantity: Decimal
    entry_price: Decimal
    mark_price: Decimal | None
    realized_usd: Decimal
    fees_usd: Decimal
    funding_usd: Decimal
    unrealized_usd: Decimal

    @property
    def net_usd(self) -> Decimal:
        return self.realized_usd + self.unrealized_usd - self.fees_usd - self.funding_usd


class PortfolioState:
    def __init__(self, initial_equity_usd: Decimal) -> None:
        if not isinstance(initial_equity_usd, Decimal) or initial_equity_usd <= ZERO:
            raise AccountingError("initial equity must be a positive Decimal")
        self._initial = initial_equity_usd
        self._cash = initial_equity_usd
        self._realized = ZERO
        self._fees = ZERO
        self._funding = ZERO
        self._pos: dict[str, _Pos] = {}
        self._fills = 0
        self._closed_trades = 0

    # ---- totals -------------------------------------------------------------------------

    @property
    def initial_equity_usd(self) -> Decimal:
        return self._initial

    @property
    def cash_usd(self) -> Decimal:
        return self._cash

    @property
    def realized_pnl_usd(self) -> Decimal:
        return self._realized

    @property
    def fees_usd(self) -> Decimal:
        return self._fees

    @property
    def funding_usd(self) -> Decimal:
        """Net funding paid (positive = paid, negative = received)."""
        return self._funding

    @property
    def unrealized_pnl_usd(self) -> Decimal:
        return sum((p.unrealized() for p in self._pos.values()), ZERO)

    @property
    def equity_usd(self) -> Decimal:
        return self._cash + self.unrealized_pnl_usd

    @property
    def fills(self) -> int:
        return self._fills

    @property
    def closed_trades(self) -> int:
        """Trades closed so far: a position returning to zero (a reversal closes one and opens the next)."""
        return self._closed_trades

    # ---- positions ----------------------------------------------------------------------

    @property
    def positions(self) -> Mapping[str, Position]:
        return {s: p.snapshot(s) for s, p in self._pos.items() if p.quantity != ZERO}

    def position(self, symbol: str) -> Position:
        p = self._pos.get(symbol)
        return Position.flat(symbol) if p is None else p.snapshot(symbol)

    def mark_price(self, symbol: str) -> Decimal | None:
        p = self._pos.get(symbol)
        return None if p is None else p.mark_price

    def gross_notional_usd(self) -> Decimal:
        total = ZERO
        for p in self._pos.values():
            if p.quantity != ZERO:
                if p.mark_price is None:
                    raise AccountingError("open position without a mark price")
                total += abs(p.quantity) * p.mark_price
        return total

    def net_notional_usd(self) -> Decimal:
        total = ZERO
        for p in self._pos.values():
            if p.quantity != ZERO:
                if p.mark_price is None:
                    raise AccountingError("open position without a mark price")
                total += p.quantity * p.mark_price
        return total

    def exposure_usd(self, symbol: str) -> Decimal:
        p = self._pos.get(symbol)
        if p is None or p.quantity == ZERO or p.mark_price is None:
            return ZERO
        return abs(p.quantity) * p.mark_price

    def symbol_totals(self, symbol: str) -> SymbolTotals:
        """Realized, fees, funding and unrealized of one symbol (zeros for a symbol the book never saw)."""
        p = self._pos.get(symbol)
        if p is None:
            return SymbolTotals(symbol, ZERO, ZERO, None, ZERO, ZERO, ZERO, ZERO)
        return SymbolTotals(
            symbol=symbol,
            quantity=p.quantity,
            entry_price=p.entry_price if p.quantity != ZERO else ZERO,
            mark_price=p.mark_price,
            realized_usd=p.realized_usd,
            fees_usd=p.fees_usd,
            funding_usd=p.funding_paid_usd,
            unrealized_usd=p.unrealized(),
        )

    @property
    def symbols_seen(self) -> tuple[str, ...]:
        return tuple(sorted(self._pos))

    # ---- events -------------------------------------------------------------------------

    def mark(self, symbol: str, price: Decimal, ts_ms: int) -> None:
        if price <= ZERO:
            raise AccountingError("mark price must be positive")
        p = self._pos.setdefault(symbol, _Pos())
        p.mark_price = price
        p.updated_ms = max(p.updated_ms, ts_ms)

    def apply_fill(self, fill: Fill) -> Decimal:
        """Book a fill; returns the realized PnL of this fill (zero when it only opens or adds)."""
        p = self._pos.setdefault(fill.symbol, _Pos())
        signed = fill.quantity if fill.side == "buy" else -fill.quantity
        q, e = p.quantity, p.entry_price
        realized = ZERO
        if q == ZERO or (q > ZERO) == (signed > ZERO):
            total = abs(q) + abs(signed)
            p.entry_price = (abs(q) * e + abs(signed) * fill.price) / total
            p.quantity = q + signed
            if q == ZERO:
                p.opened_ms = fill.fill_time_ms
        else:
            closing = min(abs(q), abs(signed))
            direction = Decimal(1) if q > ZERO else Decimal(-1)
            realized = closing * (fill.price - e) * direction
            remaining = q + signed
            if remaining == ZERO:
                p.quantity, p.entry_price = ZERO, ZERO
                self._closed_trades += 1
                p.opened_ms = None
            elif (remaining > ZERO) == (q > ZERO):
                p.quantity = remaining  # partial reduce keeps the entry price
            else:  # crossed through zero: the remainder opens at the fill price
                p.quantity, p.entry_price = remaining, fill.price
                self._closed_trades += 1
                p.opened_ms = fill.fill_time_ms
        p.realized_usd += realized
        p.fees_usd += fill.fee_usd
        p.mark_price = fill.price
        p.updated_ms = max(p.updated_ms, fill.fill_time_ms)
        self._realized += realized
        self._fees += fill.fee_usd
        self._cash += realized - fill.fee_usd
        self._fills += 1
        return realized

    def apply_funding(self, symbol: str, payment_usd: Decimal, ts_ms: int) -> None:
        """``payment_usd > 0`` is paid by the account, ``< 0`` received; cash moves immediately."""
        p = self._pos.setdefault(symbol, _Pos())
        p.funding_paid_usd += payment_usd
        p.updated_ms = max(p.updated_ms, ts_ms)
        self._funding += payment_usd
        self._cash -= payment_usd

    # ---- invariants ---------------------------------------------------------------------

    def assert_identity(self, tolerance: Decimal = IDENTITY_TOLERANCE) -> None:
        """``equity − initial == realized + unrealized − fees − funding`` and the cash identity, within tolerance.

        The per-position totals are compared with the book totals within the same tolerance: a position
        that was increased carries a volume-weighted entry price with the full 28 digits of the Decimal
        context, so its realized PnL is rounded, and two sums of rounded terms in different orders can
        differ in the last digit (10⁻²⁶ USD in the E-44 portfolio runs); a bookkeeping error is never
        that small.
        """
        realized = sum((p.realized_usd for p in self._pos.values()), ZERO)
        fees = sum((p.fees_usd for p in self._pos.values()), ZERO)
        funding = sum((p.funding_paid_usd for p in self._pos.values()), ZERO)
        if (
            abs(realized - self._realized) > tolerance
            or abs(fees - self._fees) > tolerance
            or abs(funding - self._funding) > tolerance
        ):
            raise AccountingError("per-position totals disagree with the book totals")
        expected_cash = self._initial + self._realized - self._fees - self._funding
        if abs(self._cash - expected_cash) > tolerance:
            raise AccountingError(f"cash {self._cash} != initial + realized − fees − funding = {expected_cash}")
        lhs = self.equity_usd - self._initial
        rhs = self._realized + self.unrealized_pnl_usd - self._fees - self._funding
        if abs(lhs - rhs) > tolerance:
            raise AccountingError(f"equity − initial = {lhs} but realized + unrealized − fees − funding = {rhs}")

    # ---- checkpointing ------------------------------------------------------------------

    def state_dict(self) -> dict[str, object]:
        return {
            "initial_equity_usd": str(self._initial),
            "cash_usd": str(self._cash),
            "realized_usd": str(self._realized),
            "fees_usd": str(self._fees),
            "funding_usd": str(self._funding),
            "fills": self._fills,
            "closed_trades": self._closed_trades,
            "positions": {
                s: {
                    "quantity": str(p.quantity),
                    "entry_price": str(p.entry_price),
                    "realized_usd": str(p.realized_usd),
                    "fees_usd": str(p.fees_usd),
                    "funding_paid_usd": str(p.funding_paid_usd),
                    "mark_price": None if p.mark_price is None else str(p.mark_price),
                    "updated_ms": p.updated_ms,
                    "opened_ms": p.opened_ms,
                }
                for s, p in self._pos.items()
            },
        }

    def load_state(self, state: Mapping[str, object]) -> None:
        self._initial = Decimal(str(state["initial_equity_usd"]))
        self._cash = Decimal(str(state["cash_usd"]))
        self._realized = Decimal(str(state["realized_usd"]))
        self._fees = Decimal(str(state["fees_usd"]))
        self._funding = Decimal(str(state["funding_usd"]))
        self._fills = int(str(state.get("fills", 0)))
        self._closed_trades = int(str(state.get("closed_trades", 0)))
        positions = state.get("positions", {})
        if not isinstance(positions, Mapping):
            raise AccountingError("positions must be a mapping")
        self._pos = {}
        for symbol, raw in positions.items():
            if not isinstance(raw, Mapping):
                raise AccountingError("bad position state")
            mark = raw.get("mark_price")
            opened = raw.get("opened_ms")
            self._pos[str(symbol)] = _Pos(
                quantity=Decimal(str(raw["quantity"])),
                entry_price=Decimal(str(raw["entry_price"])),
                realized_usd=Decimal(str(raw["realized_usd"])),
                fees_usd=Decimal(str(raw["fees_usd"])),
                funding_paid_usd=Decimal(str(raw["funding_paid_usd"])),
                mark_price=None if mark is None else Decimal(str(mark)),
                updated_ms=int(str(raw.get("updated_ms", 0))),
                opened_ms=None if opened is None else int(str(opened)),
            )
        self.assert_identity()


__all__ = ["IDENTITY_TOLERANCE", "MONEY", "AccountingError", "PortfolioState", "SymbolTotals", "quantize_money"]
