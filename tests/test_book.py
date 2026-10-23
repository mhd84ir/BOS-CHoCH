"""Position accounting (plan task E-16; matrix row "PnL accounting"): the identity holds for random fill sequences."""

from __future__ import annotations

from decimal import Decimal

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from cts.core.types import Fill
from cts.execution.book import AccountingError, PortfolioState

SYMBOL = "BTCUSDT"


def _fill(side: str, qty: str, price: str, fee: str = "0", t: int = 1, liq: bool = False, symbol: str = SYMBOL) -> Fill:
    return Fill(f"o-{t}", t, symbol, side, Decimal(price), Decimal(qty), Decimal(fee), False, liq)


class TestHandCases:
    def test_open_mark_reduce_cross_and_identity(self) -> None:
        book = PortfolioState(Decimal("2000"))
        book.apply_fill(_fill("buy", "0.02", "50000", "0.4", t=1))
        pos = book.position(SYMBOL)
        assert pos.quantity == Decimal("0.02") and pos.entry_price == Decimal("50000")
        assert book.cash_usd == Decimal("1999.6") and book.equity_usd == Decimal("1999.6")
        book.mark(SYMBOL, Decimal("51000"), 2)
        assert book.unrealized_pnl_usd == Decimal("20") and book.equity_usd == Decimal("2019.6")
        assert book.gross_notional_usd() == Decimal("1020") and book.net_notional_usd() == Decimal("1020")
        realized = book.apply_fill(_fill("sell", "0.01", "52000", "0.52", t=3))
        assert realized == Decimal("20") and book.realized_pnl_usd == Decimal("20")
        assert book.position(SYMBOL).quantity == Decimal("0.01") and book.position(SYMBOL).entry_price == 50000
        assert book.closed_trades == 0
        realized = book.apply_fill(_fill("sell", "0.03", "49000", "1.47", t=4))  # crosses zero
        assert realized == Decimal("-10")
        pos = book.position(SYMBOL)
        assert pos.quantity == Decimal("-0.02") and pos.entry_price == Decimal("49000") and book.closed_trades == 1
        book.apply_funding(SYMBOL, Decimal("-0.5"), 5)  # a short receiving funding
        assert book.funding_usd == Decimal("-0.5")
        book.mark(SYMBOL, Decimal("48000"), 6)
        assert book.unrealized_pnl_usd == Decimal("20")
        book.assert_identity()
        expected = book.realized_pnl_usd + book.unrealized_pnl_usd - book.fees_usd - book.funding_usd
        assert book.equity_usd - book.initial_equity_usd == expected
        assert book.fills == 3
        book.apply_fill(_fill("buy", "0.02", "48000", "0.96", t=7))
        assert book.position(SYMBOL).is_flat and book.closed_trades == 2 and book.positions == {}
        book.assert_identity()

    def test_weighted_entry_on_adds(self) -> None:
        book = PortfolioState(Decimal("10000"))
        book.apply_fill(_fill("buy", "1", "100", t=1))
        book.apply_fill(_fill("buy", "3", "200", t=2))
        assert book.position(SYMBOL).entry_price == Decimal("175")
        book.apply_fill(_fill("sell", "4", "175", t=3))
        assert book.realized_pnl_usd == 0 and book.position(SYMBOL).is_flat

    def test_corruption_is_detected(self) -> None:
        book = PortfolioState(Decimal("100"))
        book.apply_fill(_fill("buy", "1", "10", t=1))
        book._cash += Decimal("0.001")  # simulate a bookkeeping bug
        with pytest.raises(AccountingError):
            book.assert_identity()
        with pytest.raises(AccountingError):
            PortfolioState(Decimal("0"))

    def test_vwap_entries_across_symbols_keep_the_identity_within_tolerance(self) -> None:
        """Increases give 28-digit VWAP entry prices; the per-position and book totals may differ by 1e-26."""
        book = PortfolioState(Decimal("10000"))
        t = 0
        for sym, price_a, price_b in (("A", "14.91", "15.37"), ("B", "28.95", "27.11"), ("C", "33.45", "35.01")):
            for side, price in (("sell", price_a), ("sell", price_b), ("buy", price_a), ("sell", price_b)):
                t += 1
                qty = "164.28150558" if side == "sell" else "97.27649923"
                book.apply_fill(_fill(side, qty, price, "0.001", t=t, symbol=sym))
            book.mark(sym, Decimal(price_b), t)
        book.assert_identity()
        book._realized += Decimal("0.001")  # a real bookkeeping error is still caught
        with pytest.raises(AccountingError):
            book.assert_identity()

    def test_state_round_trip(self) -> None:
        book = PortfolioState(Decimal("2000"))
        book.apply_fill(_fill("buy", "0.02", "50000", "0.4", t=1))
        book.apply_funding(SYMBOL, Decimal("0.1"), 2)
        book.mark(SYMBOL, Decimal("50500"), 3)
        state = book.state_dict()
        other = PortfolioState(Decimal("1"))
        other.load_state(state)
        assert other.state_dict() == state and other.equity_usd == book.equity_usd
        assert other.position(SYMBOL) == book.position(SYMBOL)


fills = st.lists(
    st.tuples(
        st.sampled_from(["buy", "sell"]),
        st.decimals(min_value=Decimal("0.00000001"), max_value=Decimal("5"), places=8),
        st.decimals(min_value=Decimal("1"), max_value=Decimal("100000"), places=2),
        st.decimals(min_value=Decimal("0"), max_value=Decimal("10"), places=8),
        st.decimals(min_value=Decimal("-5"), max_value=Decimal("5"), places=8),
    ),
    min_size=1,
    max_size=40,
)


@settings(max_examples=150)
@given(fills)
def test_identity_holds_for_random_fill_sequences(
    seq: list[tuple[str, Decimal, Decimal, Decimal, Decimal]],
) -> None:
    book = PortfolioState(Decimal("1000000"))
    realized_check = Decimal(0)
    for t, (side, qty, price, fee, funding) in enumerate(seq, start=1):
        realized_check += book.apply_fill(_fill(side, str(qty), str(price), str(fee), t=t))
        book.apply_funding(SYMBOL, funding, t)
        book.mark(SYMBOL, price, t)
        book.assert_identity()
        lhs = book.equity_usd - book.initial_equity_usd
        rhs = book.realized_pnl_usd + book.unrealized_pnl_usd - book.fees_usd - book.funding_usd
        assert abs(lhs - rhs) <= Decimal("1e-9")
    assert realized_check == book.realized_pnl_usd
    net_qty = sum((q if s == "buy" else -q for s, q, _, _, _ in seq), Decimal(0))
    assert book.position(SYMBOL).quantity == net_qty
