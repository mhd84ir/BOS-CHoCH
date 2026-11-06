"""The registered per-leg, per-symbol decomposition of a run and the statistics built on it (task E-46).

Everything here is computed from the artifacts of one run (:class:`~cts.analytics.artifacts.RunArtifacts`) exactly
as ``docs/HYPOTHESIS_H3.md`` §8 pre-registers it, with the audit's reconstruction
(``docs/decisions/status_audit_2026-10-23_evidence/attribution.py``) and the calibration script
``docs/HYPOTHESIS_H3_calibration/analyze_run.py`` outputs (1)–(4), (8) and (10) as the reference computations:

* **price PnL** per symbol and bar ``= q_prev × (c_t − c_prev) + Σ_fills s_f × qty_f × (c_t − p_f)`` — the position
  carried into the bar times the close change, plus each of the bar's fills from its price to the close
  (``s_f = +1`` buy, ``−1`` sell; ``c`` the kline close of ``per_bar.csv``; a fill belongs to the bar it was filled
  in, ``bar_open_time_ms``); the position carried into a symbol's first in-window bar is flat (the warm-up trades
  nothing);
* the **leg of a bar** is the sign of the position after its fills (a bar that ends flat belongs to the side it held
  before; a bar that starts and ends flat with fills inside it is counted long, as the reference does — it never
  happens in H3, which closes and opens a side at different decisions);
* **funding** per settlement is signed by the position at the settlement (positive = received), per leg by that sign;
  **fees** per fill by the leg of the fill's bar;
* **net = price + funding − fees**, per leg, per symbol and in total; the **funding share of net** ``= net funding /
  net``; the **E3 consumption ratio** ``= max(0, −price PnL) / net funding received`` (infinite when the net funding
  received is not positive);
* the sums **tie to ``metrics.json`` to the cent** (``gross_pnl_usd``, ``funding_usd``, ``fees_usd``,
  ``funding_received_usd``, ``funding_paid_usd``): :func:`decompose` raises :class:`DecompositionError` when they do
  not, because every number downstream (E3, E8, E9, the labels) is only as good as that identity.

On top of it: the **concentration** statistics of §8 (the per-symbol net table, E8's descending algebraic ranking,
the Herfindahl index of |net| and its inverse, the one-sided names, the pre-stated labels), the **delisting
sensitivity** of §7.6 / §8 (the forced closes with their fills' PnL, E9's signed contribution and share, the E-45
delisting-window closes reported alongside, an old and a new name of a rename reported side by side through the
registry's rename history and never merged), the **closed symbol-trades** of §1.5 (one trade reconstruction per
symbol), the **decision days with a full book** (§1.5: exactly ``k`` names per leg for H3a, at least ``k`` for H3b)
and the **expectancy as a ratio of sums** (§1.5, E2). Interpretation is pre-stated in the document and reproduced
in the labels; nothing here decides anything.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from decimal import Decimal
from typing import Final

from cts.analytics.artifacts import ForcedCloseRecord, PerBarRecord, RunArtifacts
from cts.analytics.metrics import Trade, trades_by_symbol
from cts.core.time import MS_PER_DAY, MS_PER_HOUR
from cts.data.symbol_registry import NO_SUCCESSOR, Rename, SymbolRegistry
from cts.strategies.catalog import strategy_full_book_rule, strategy_is_buffered
from cts.strategies.tsm import FULL_BOOK_ALL_SIGNALLED

CENT: Final[float] = 0.005
LONG: Final[str] = "long"
SHORT: Final[str] = "short"
#: §8 "Concentration": the one-sided rule (≥ 90 % of held bars on one side, ≥ 10 % of |net|), the reversal label
#: (three or more one-sided names on the long side) and the "concentrated" label (fewer than 10 effective names).
ONE_SIDED_BARS_SHARE: Final[float] = 0.90
ONE_SIDED_MIN_SHARE_OF_NET: Final[float] = 0.10
REVERSAL_MIN_LONG_NAMES: Final[int] = 3
CONCENTRATED_EFFECTIVE_NAMES: Final[float] = 10.0
#: §8 "Per-leg and funding-versus-price decomposition": the pre-stated interpretation of a result.
LABEL_LONG_LEG_PRICE: Final[str] = "long-leg price, not carry"
LABEL_REVERSAL: Final[str] = "the long leg is a reversal of sold-off names"
LABEL_CONCENTRATED: Final[str] = "concentrated"
LABEL_DELISTING_DEPENDENT: Final[str] = "delisting-dependent"
FUNDING_SHARE_CARRY_MIN: Final[float] = 0.25
LONG_LEG_PRICE_SHARE_MAX: Final[float] = 0.5


class DecompositionError(RuntimeError):
    """The reconstruction does not tie to ``metrics.json`` to the cent (or the artifacts cannot be decomposed)."""


# --------------------------------------------------------------------------------------
# totals
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class LegTotals:
    price_pnl_usd: float
    funding_received_usd: float
    funding_paid_usd: float
    fees_usd: float

    @property
    def funding_usd(self) -> float:
        """Net funding, positive = received (received − paid)."""
        return self.funding_received_usd - self.funding_paid_usd

    @property
    def net_usd(self) -> float:
        return self.price_pnl_usd + self.funding_usd - self.fees_usd

    def to_dict(self) -> dict[str, object]:
        return {**asdict(self), "funding_usd": self.funding_usd, "net_usd": self.net_usd}


@dataclass(frozen=True, slots=True)
class SymbolTotals:
    symbol: str
    price_pnl_usd: float
    funding_received_usd: float
    funding_paid_usd: float
    fees_usd: float
    long_bars: int
    short_bars: int
    fills: int
    settlements: int

    @property
    def funding_usd(self) -> float:
        return self.funding_received_usd - self.funding_paid_usd

    @property
    def net_usd(self) -> float:
        return self.price_pnl_usd + self.funding_usd - self.fees_usd

    @property
    def held_bars(self) -> int:
        return self.long_bars + self.short_bars

    def to_dict(self) -> dict[str, object]:
        return {**asdict(self), "funding_usd": self.funding_usd, "net_usd": self.net_usd, "held_bars": self.held_bars}


@dataclass(frozen=True, slots=True)
class TieOut:
    quantity: str
    computed: float
    recorded: float

    @property
    def difference(self) -> float:
        return self.computed - self.recorded

    @property
    def ties(self) -> bool:
        return abs(self.difference) < CENT

    def to_dict(self) -> dict[str, object]:
        return {**asdict(self), "difference": self.difference, "ties_to_the_cent": self.ties}


@dataclass(slots=True)
class Decomposition:
    trial_id: str
    long: LegTotals
    short: LegTotals
    total: LegTotals
    by_symbol: dict[str, SymbolTotals]  # descending algebraic order of net (E8's ranking)
    tie_outs: tuple[TieOut, ...]
    labels: tuple[str, ...]

    @property
    def net_usd(self) -> float:
        return self.total.net_usd

    @property
    def net_funding_received_usd(self) -> float:
        """E3 (i): funding received − funding paid over the window."""
        return self.total.funding_usd

    @property
    def funding_share_of_net(self) -> float | None:
        return self.total.funding_usd / self.net_usd if self.net_usd != 0.0 else None

    @property
    def e3_consumption(self) -> float:
        """E3 (ii): ``max(0, −price PnL) / net funding received``; infinite when no net funding was received."""
        nf = self.net_funding_received_usd
        if nf <= 0.0:
            return math.inf
        return max(0.0, -self.total.price_pnl_usd) / nf

    @property
    def long_leg_price_share_of_net(self) -> float | None:
        return self.long.price_pnl_usd / self.net_usd if self.net_usd != 0.0 else None

    @property
    def ties_to_the_cent(self) -> bool:
        return all(t.ties for t in self.tie_outs)

    def to_dict(self) -> dict[str, object]:
        return {
            "trial_id": self.trial_id,
            "long": self.long.to_dict(),
            "short": self.short.to_dict(),
            "total": self.total.to_dict(),
            "net_usd": self.net_usd,
            "net_funding_received_usd": self.net_funding_received_usd,
            "funding_share_of_net": self.funding_share_of_net,
            "e3_consumption": _finite(self.e3_consumption),
            "long_leg_price_share_of_net": self.long_leg_price_share_of_net,
            "by_symbol": {s: t.to_dict() for s, t in self.by_symbol.items()},
            "tie_outs": [t.to_dict() for t in self.tie_outs],
            "ties_to_the_cent": self.ties_to_the_cent,
            "labels": list(self.labels),
        }


def _finite(x: float) -> float | str:
    return x if math.isfinite(x) else str(x)


class _Acc:
    __slots__ = ("fees", "fills", "long_bars", "paid", "price", "received", "settlements", "short_bars")

    def __init__(self) -> None:
        self.price: list[float] = []
        self.received = 0.0
        self.paid = 0.0
        self.fees = 0.0
        self.long_bars = 0
        self.short_bars = 0
        self.fills = 0
        self.settlements = 0


def _leg_of(q: float, q_prev: float) -> str | None:
    if q > 0.0 or (q == 0.0 and q_prev > 0.0):
        return LONG
    if q < 0.0 or (q == 0.0 and q_prev < 0.0):
        return SHORT
    return None


def decompose(run: RunArtifacts, *, require_tie: bool = True) -> Decomposition:
    """The registered decomposition (module docstring); raises when the sums do not tie to ``metrics.json``."""
    fills_by: dict[tuple[str, int], list[tuple[float, float, float]]] = {}
    for f in run.fills:
        signed = 1.0 if f.side == "buy" else -1.0
        fills_by.setdefault((f.symbol, f.bar_open_ms), []).append((signed, f.quantity, f.price))
    fees_by: dict[tuple[str, int], float] = {}
    for f in run.fills:
        key = (f.symbol, f.bar_open_ms)
        fees_by[key] = fees_by.get(key, 0.0) + f.fee_usd
    per_symbol: dict[str, _Acc] = {}
    leg_price: dict[str, list[float]] = {LONG: [], SHORT: []}
    leg_fees: dict[str, float] = {LONG: 0.0, SHORT: 0.0}
    for symbol, rows in run.per_bar_by_symbol().items():
        acc = per_symbol.setdefault(symbol, _Acc())
        q_prev, c_prev = 0.0, math.nan
        for r in rows:
            c, q = r.close_usd, r.position_quantity
            if not math.isfinite(c):
                raise DecompositionError(f"{run.trial_id}: {symbol} has no close at {r.close_time_ms}")
            pnl = q_prev * (c - c_prev) if q_prev != 0.0 else 0.0
            leg = _leg_of(q, q_prev)
            key = (symbol, r.close_time_ms - MS_PER_HOUR + 1)
            bar_fills = fills_by.get(key)
            if bar_fills:
                for signed, qty, price in bar_fills:
                    pnl += signed * qty * (c - price)
                acc.fills += len(bar_fills)
                acc.fees += fees_by[key]
                leg_fees[leg or LONG] += fees_by[key]
            acc.price.append(pnl)
            if leg is not None:
                leg_price[leg].append(pnl)
            if q > 0.0:
                acc.long_bars += 1
            elif q < 0.0:
                acc.short_bars += 1
            q_prev, c_prev = q, c
    leg_received = {LONG: 0.0, SHORT: 0.0}
    leg_paid = {LONG: 0.0, SHORT: 0.0}
    for ev in run.funding:
        if ev.position_quantity == 0.0:
            continue
        acc = per_symbol.setdefault(ev.symbol, _Acc())
        acc.settlements += 1
        leg = LONG if ev.position_quantity > 0.0 else SHORT
        received = -ev.payment_usd  # the file's sign: positive = paid
        if received >= 0.0:
            acc.received += received
            leg_received[leg] += received
        else:
            acc.paid -= received
            leg_paid[leg] -= received
    by_symbol = {
        s: SymbolTotals(
            symbol=s,
            price_pnl_usd=math.fsum(a.price),
            funding_received_usd=a.received,
            funding_paid_usd=a.paid,
            fees_usd=a.fees,
            long_bars=a.long_bars,
            short_bars=a.short_bars,
            fills=a.fills,
            settlements=a.settlements,
        )
        for s, a in per_symbol.items()
    }
    ranked = dict(sorted(by_symbol.items(), key=lambda kv: (-kv[1].net_usd, kv[0])))
    long = LegTotals(math.fsum(leg_price[LONG]), leg_received[LONG], leg_paid[LONG], leg_fees[LONG])
    short = LegTotals(math.fsum(leg_price[SHORT]), leg_received[SHORT], leg_paid[SHORT], leg_fees[SHORT])
    total = LegTotals(
        math.fsum(t.price_pnl_usd for t in by_symbol.values()),
        math.fsum(t.funding_received_usd for t in by_symbol.values()),
        math.fsum(t.funding_paid_usd for t in by_symbol.values()),
        math.fsum(t.fees_usd for t in by_symbol.values()),
    )
    m = run.metrics

    def recorded(key: str) -> float:
        value = m.get(key)
        if value is None:
            raise DecompositionError(f"{run.trial_id}: metrics.json lacks {key!r}")
        return float(str(value))

    tie_outs = (
        TieOut("gross_pnl_usd", total.price_pnl_usd, recorded("gross_pnl_usd")),
        TieOut("funding_usd", total.funding_usd, -recorded("funding_usd")),  # metrics: positive = paid
        TieOut("fees_usd", total.fees_usd, recorded("fees_usd")),
        TieOut("funding_received_usd", total.funding_received_usd, recorded("funding_received_usd")),
        TieOut("funding_paid_usd", total.funding_paid_usd, recorded("funding_paid_usd")),
        TieOut("net_pnl_usd", total.net_usd, recorded("net_pnl_usd")),
    )
    if require_tie:
        off = [t for t in tie_outs if not t.ties]
        if off:
            raise DecompositionError(
                f"{run.trial_id}: the reconstruction does not tie to metrics.json to the cent: "
                + "; ".join(f"{t.quantity} computed {t.computed:.4f} recorded {t.recorded:.4f}" for t in off)
            )
    out = Decomposition(run.trial_id, long, short, total, ranked, tie_outs, ())
    out.labels = decomposition_labels(out)
    return out


def decomposition_labels(d: Decomposition) -> tuple[str, ...]:
    """§8: funding share of net below 25 % *and* the long leg's price PnL above half of net → the pre-stated label."""
    share, long_share = d.funding_share_of_net, d.long_leg_price_share_of_net
    if d.net_usd > 0.0 and share is not None and long_share is not None:
        if share < FUNDING_SHARE_CARRY_MIN and long_share > LONG_LEG_PRICE_SHARE_MAX:
            return (LABEL_LONG_LEG_PRICE,)
    return ()


# --------------------------------------------------------------------------------------
# concentration (§8; E8)
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class OneSidedName:
    symbol: str
    side: str
    held_bars: int
    share_of_net: float

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class Concentration:
    net_usd: float
    top: tuple[SymbolTotals, ...]  # the top 8 of the descending algebraic ranking
    bottom: tuple[SymbolTotals, ...]  # the bottom 5
    top3_symbols: tuple[str, ...]
    top3_usd: float
    top3_share_of_net: float | None  # None unless net > 0 (E8's precondition)
    net_without_top3_usd: float
    positive_contributions_usd: float
    top3_share_of_positive: float | None
    symbols: int
    symbols_positive: int
    symbols_negative: int
    hhi: float | None  # Herfindahl index of |net| by symbol
    effective_names: float | None  # 1 / HHI
    one_sided: tuple[OneSidedName, ...]
    labels: tuple[str, ...]

    def to_dict(self) -> dict[str, object]:
        return {
            "net_usd": self.net_usd,
            "top": [t.to_dict() for t in self.top],
            "bottom": [t.to_dict() for t in self.bottom],
            "top3_symbols": list(self.top3_symbols),
            "top3_usd": self.top3_usd,
            "top3_share_of_net": self.top3_share_of_net,
            "net_without_top3_usd": self.net_without_top3_usd,
            "positive_contributions_usd": self.positive_contributions_usd,
            "top3_share_of_positive": self.top3_share_of_positive,
            "symbols": self.symbols,
            "symbols_positive": self.symbols_positive,
            "symbols_negative": self.symbols_negative,
            "hhi": self.hhi,
            "effective_names": self.effective_names,
            "one_sided": [o.to_dict() for o in self.one_sided],
            "labels": list(self.labels),
        }


def concentration(d: Decomposition, *, top_n: int = 8, bottom_n: int = 5) -> Concentration:
    """The per-symbol net table and the concentration diagnostics of §8 (``analyze_run.py`` output (3))."""
    ranked = list(d.by_symbol.values())  # descending algebraic order (E8)
    net = d.net_usd
    top3 = ranked[:3]
    top3_sum = math.fsum(t.net_usd for t in top3)
    positive = math.fsum(t.net_usd for t in ranked if t.net_usd > 0.0)
    abs_total = math.fsum(abs(t.net_usd) for t in ranked)
    hhi = math.fsum((abs(t.net_usd) / abs_total) ** 2 for t in ranked) if abs_total > 0.0 else None
    one_sided: list[OneSidedName] = []
    for t in ranked:
        held = t.held_bars
        if held == 0 or net == 0.0:
            continue
        if max(t.long_bars, t.short_bars) / held >= ONE_SIDED_BARS_SHARE and abs(t.net_usd) >= abs(net) * (
            ONE_SIDED_MIN_SHARE_OF_NET
        ):
            side = LONG if t.long_bars >= t.short_bars else SHORT
            one_sided.append(OneSidedName(t.symbol, side, held, t.net_usd / net))
    one_sided.sort(key=lambda o: -abs(o.share_of_net))
    labels: list[str] = []
    if hhi is not None and 1.0 / hhi < CONCENTRATED_EFFECTIVE_NAMES:
        labels.append(LABEL_CONCENTRATED)
    if sum(1 for o in one_sided if o.side == LONG) >= REVERSAL_MIN_LONG_NAMES:
        labels.append(LABEL_REVERSAL)
    return Concentration(
        net_usd=net,
        top=tuple(ranked[:top_n]),
        bottom=tuple(ranked[-bottom_n:]) if len(ranked) > bottom_n else tuple(ranked),
        top3_symbols=tuple(t.symbol for t in top3),
        top3_usd=top3_sum,
        top3_share_of_net=top3_sum / net if net > 0.0 else None,
        net_without_top3_usd=net - top3_sum,
        positive_contributions_usd=positive,
        top3_share_of_positive=top3_sum / positive if positive > 0.0 else None,
        symbols=len(ranked),
        symbols_positive=sum(1 for t in ranked if t.net_usd > 0.0),
        symbols_negative=sum(1 for t in ranked if t.net_usd < 0.0),
        hhi=hhi,
        effective_names=None if hhi is None or hhi == 0.0 else 1.0 / hhi,
        one_sided=tuple(one_sided),
        labels=tuple(labels),
    )


@dataclass(frozen=True, slots=True)
class E8Result:
    """The E8 kill of §8 on a :class:`Concentration`: evaluated only when net > 0 (E2 has killed otherwise)."""

    evaluated: bool
    net_usd: float
    top3_symbols: tuple[str, ...]
    top3_usd: float
    top3_share_of_net: float | None
    net_without_top3_usd: float
    share_level: float
    without_level: float
    fires_share_rule: bool
    fires_without_rule: bool

    @property
    def killed(self) -> bool:
        return self.evaluated and (self.fires_share_rule or self.fires_without_rule)

    def to_dict(self) -> dict[str, object]:
        return {**asdict(self), "top3_symbols": list(self.top3_symbols), "killed": self.killed}


def e8_rule(c: Concentration, *, share_max: float, without_min: float) -> E8Result:
    """``top3 / net > share_max`` or ``net − top3 ≤ without_min`` (0.0 in the document), when ``net > 0``."""
    evaluated = c.net_usd > 0.0
    share = c.top3_share_of_net
    return E8Result(
        evaluated=evaluated,
        net_usd=c.net_usd,
        top3_symbols=c.top3_symbols,
        top3_usd=c.top3_usd,
        top3_share_of_net=share,
        net_without_top3_usd=c.net_without_top3_usd,
        share_level=share_max,
        without_level=without_min,
        fires_share_rule=evaluated and share is not None and share > share_max,
        fires_without_rule=evaluated and c.net_without_top3_usd <= without_min,
    )


# --------------------------------------------------------------------------------------
# closed symbol-trades, full-book days, expectancy (§1.5)
# --------------------------------------------------------------------------------------


def symbol_trades(run: RunArtifacts) -> dict[str, list[Trade]]:
    """§1.5: one trade reconstruction per symbol in the portfolio book (a reversal closes one and opens the next)."""
    return trades_by_symbol(run.fills, run.funding)


def closed_symbol_trades(run: RunArtifacts, *, start_ms: int | None = None, end_ms: int | None = None) -> int:
    """§1.5: closing fills whose fill time lies inside ``[start_ms, end_ms]`` (the run's window by default)."""
    count = 0
    for trades in symbol_trades(run).values():
        for t in trades:
            if t.close_ms is None:
                continue
            if start_ms is not None and t.close_ms < start_ms:
                continue
            if end_ms is not None and t.close_ms > end_ms:
                continue
            count += 1
    return count


def expectancy_ratio_of_sums(trades: Sequence[Trade]) -> float | None:
    """E2: Σ net PnL of the closed trades ÷ Σ their entry notionals (§1.5: the ratio of sums, not a mean of ratios)."""
    closed = [t for t in trades if t.is_closed]
    notional = math.fsum(t.notional_usd for t in closed)
    if not closed or notional <= 0.0:
        return None
    return math.fsum(t.net_pnl_usd for t in closed) / notional


@dataclass(frozen=True, slots=True)
class FullBookDays:
    decision_days: int
    full_book_days: int  # T4's count: both legs at the designed size k = ⌊q × N⌉ (6 for the primary configuration)
    full_book_days_by_days_own_k: int  # the same rule with each day's own k = ⌊q × ranked⌉ (reported, not T4); H5: the
    # all_signalled rule on each day's own universe, warm or not (T4's count also needs top_n and a warm estimator)
    k: int  # the designed leg size
    rule: str  # "exactly_k_per_leg" (H3a) | "at_least_k_per_leg" (H3b) | "no_legs" (a baseline) | "all_signalled" (H5)
    leg_sizes: tuple[int, ...]  # the distinct per-day k of the decision records

    def to_dict(self) -> dict[str, object]:
        return {**asdict(self), "leg_sizes": list(self.leg_sizes)}


def designed_leg_size(run: RunArtifacts) -> int:
    """``⌊entry_quantile × top_n⌉`` from the strategy parameters of ``config.json``; 0 for a strategy without legs."""
    params = run.config.get("params")
    if not isinstance(params, Mapping):
        return 0
    legs, universe = params.get("legs"), params.get("universe")
    if not isinstance(legs, Mapping) or not isinstance(universe, Mapping):
        return 0
    try:
        q = Decimal(str(legs.get("entry_quantile", 0)))
        n = int(str(universe.get("top_n", 0)))
    except (ValueError, ArithmeticError):
        return 0
    return int(Decimal(n) * q) if n > 0 and q > 0 else 0


def full_book_decision_days(run: RunArtifacts, *, k: int | None = None, at_least: bool | None = None) -> FullBookDays:
    """§1.5: a decision at which both legs hold their full size (``analyze_run.py`` output (10) is the reference).

    The full size is the **designed** leg size ``k = ⌊q × N⌉`` of the pre-registered universe (6 for ``N = 30``,
    ``q = 0.20``): a day whose universe is thinner than ``N`` (the first weeks of the burn-in) has no full book, which
    is how the document's burn-in counts (156 of 184 for H3a) were made; the count under each day's own ``k`` is
    reported alongside. An unbuffered ranked book (``rank_carry`` H3a, ``rank_momentum`` H4a): exactly ``k`` names
    per leg; a buffered one (``rank_carry_buffered`` H3b, ``rank_momentum_buffered`` H4b): at least ``k`` per leg.
    ``at_least`` defaults from the run's strategy class (:func:`cts.strategies.catalog.strategy_is_buffered`); a
    baseline (no ``leg_size`` record) has no full book. A directional book (H5a, H5b, ``naive_tsm``) has no legs of a
    designed size: its class declares the ``all_signalled`` rule (:func:`_all_signalled_days`), unless the caller
    asks for a leg rule by passing ``k`` or ``at_least``; docs/HYPOTHESIS_H5.md §1.5 restates T4's count on it.
    """
    decisions = [a for a in run.allocations if a.get("in_window")]
    if k is None and at_least is None and strategy_full_book_rule(run.strategy_id) == FULL_BOOK_ALL_SIGNALLED:
        return _all_signalled_days(decisions, designed_universe_size(run))
    if at_least is None:
        at_least = strategy_is_buffered(run.strategy_id)  # the strategy's ``buffered`` attribute (E-52a), not a name
    if k is None:
        k = designed_leg_size(run)
    full = full_own = 0
    sizes: set[int] = set()
    for a in decisions:
        own = a.get("leg_size")
        if not isinstance(own, int) or isinstance(own, bool) or own <= 0:
            continue
        sizes.add(own)
        n_short, n_long = _length(a.get("short_leg")), _length(a.get("long_leg"))
        if k > 0 and ((n_short >= k and n_long >= k) if at_least else (n_short == k and n_long == k)):
            full += 1
        if (n_short >= own and n_long >= own) if at_least else (n_short == own and n_long == own):
            full_own += 1
    rule = "no_legs" if not sizes else ("at_least_k_per_leg" if at_least else "exactly_k_per_leg")
    return FullBookDays(len(decisions), full, full_own, k, rule, tuple(sorted(sizes)))


def designed_universe_size(run: RunArtifacts) -> int:
    """``params.universe.top_n`` of ``config.json``; 0 for a run that does not record one."""
    params = run.config.get("params")
    universe = params.get("universe") if isinstance(params, Mapping) else None
    top_n = universe.get("top_n") if isinstance(universe, Mapping) else None
    return _count(top_n)


def _all_signalled_days(decisions: Sequence[Mapping[str, object]], top_n: int) -> FullBookDays:
    """The ``all_signalled`` rule of a directional book, read from the decision record's counts: at least one universe
    name has a non-zero signal and every such name is held (H5a, ``naive_tsm``) or held or inside the band (H5b). A
    signalled name that could not be held for want of a volatility fails it; a record without the counts fails it
    (fail closed). The rule alone had no bite on the smoke runs (92 of 92, the days without exposure and the universe
    of 25 included), so **T4's count** (``full_book_days``, docs/HYPOTHESIS_H5.md §1.5) also asks that the day's
    universe stands at the designed ``top_n`` and that the basket estimator is warm (``vol_warm``: a day without
    exposure is not a full book); the rule alone is reported in ``full_book_days_by_days_own_k``."""
    full = own = 0
    for a in decisions:
        accounted = sum(_count(a.get(key)) for key in ("held_long", "held_short", "banded"))
        signalled = _count(a.get("signalled"))
        if signalled > 0 and accounted == signalled:
            own += 1
            if top_n > 0 and _count(a.get("universe_size")) == top_n and a.get("vol_warm") is True:
                full += 1
    return FullBookDays(len(decisions), full, own, 0, FULL_BOOK_ALL_SIGNALLED, ())


def _count(value: object) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def _length(value: object) -> int:
    return len(value) if isinstance(value, list) else 0


# --------------------------------------------------------------------------------------
# delisting sensitivity (§7.6, §8; E9)
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ForcedCloseReport:
    symbol: str
    reason: str
    ts_ms: int
    position_quantity: float
    fill_price: float | None
    fee_usd: float | None
    closed_trade_net_usd: float | None  # the trade the forced fill closed (price − fees − funding), None without a fill
    symbol_net_usd: float  # the name's whole net over the window (E9 uses this)
    successor: str | None  # the registry's rename link (new name), NO_SUCCESSOR when the klines simply stopped
    successor_effective_ms: int | None
    successor_net_usd: float | None  # the new name's own net in this run, reported side by side, never merged

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class DelistingWindowReport:
    """The E-45 delisting-window activity of one symbol (``delisting_windows.jsonl``, ``decisions.jsonl``)."""

    symbol: str
    entries: int
    exits: int
    triggers: tuple[str, ...]
    close_decisions: int  # risk decisions with source ``delisting_window``
    first_entry_ms: int | None

    def to_dict(self) -> dict[str, object]:
        return {**asdict(self), "triggers": list(self.triggers)}


@dataclass(frozen=True, slots=True)
class DelistingSensitivity:
    forced_closes: tuple[ForcedCloseReport, ...]
    forced_closed_symbols: tuple[str, ...]
    contribution_usd: float  # E9: the signed sum of the forced-closed names' nets
    net_usd: float
    share_of_abs_net: float | None  # contribution / |net|
    net_without_usd: float
    delisting_windows: tuple[DelistingWindowReport, ...]
    renames_in_run: tuple[tuple[str, str, int], ...]  # (old, new, effective_ms) for names of the run, side by side
    labels: tuple[str, ...]

    def to_dict(self) -> dict[str, object]:
        return {
            "forced_closes": [f.to_dict() for f in self.forced_closes],
            "forced_closed_symbols": list(self.forced_closed_symbols),
            "contribution_usd": self.contribution_usd,
            "net_usd": self.net_usd,
            "share_of_abs_net": self.share_of_abs_net,
            "net_without_usd": self.net_without_usd,
            "delisting_windows": [w.to_dict() for w in self.delisting_windows],
            "renames_in_run": [list(r) for r in self.renames_in_run],
            "labels": list(self.labels),
        }


def delisting_sensitivity(
    run: RunArtifacts,
    d: Decomposition,
    *,
    registry: SymbolRegistry | None = None,
    share_level: float | None = None,
) -> DelistingSensitivity:
    """§8 "Delisting sensitivity" (``analyze_run.py`` output (8)) with the E-45 window closes and the rename links."""
    trades = symbol_trades(run)
    renames: dict[str, Rename] = {}
    if registry is not None:
        for r in registry.renames():
            renames[r.old_symbol] = r
    reports: list[ForcedCloseReport] = []
    for fc in sorted(run.forced_closes, key=lambda e: (e.ts_ms, e.symbol)):
        closed_net: float | None = None
        if fc.fill_order_id is not None:
            for t in trades.get(fc.symbol, []):
                if t.close_ms == fc.ts_ms:
                    closed_net = t.net_pnl_usd
                    break
        link = renames.get(fc.symbol)
        successor_net: float | None = None
        if link is not None and link.has_successor and link.new_symbol in d.by_symbol:
            successor_net = d.by_symbol[link.new_symbol].net_usd
        totals = d.by_symbol.get(fc.symbol)
        reports.append(
            ForcedCloseReport(
                symbol=fc.symbol,
                reason=fc.reason,
                ts_ms=fc.ts_ms,
                position_quantity=fc.position_quantity,
                fill_price=fc.fill_price,
                fee_usd=fc.fee_usd,
                closed_trade_net_usd=closed_net,
                symbol_net_usd=0.0 if totals is None else totals.net_usd,
                successor=None if link is None else link.new_symbol,
                successor_effective_ms=None if link is None else link.effective_ms,
                successor_net_usd=successor_net,
            )
        )
    symbols = tuple(sorted({r.symbol for r in reports}))
    contribution = math.fsum(d.by_symbol[s].net_usd for s in symbols if s in d.by_symbol)
    net = d.net_usd
    share = contribution / abs(net) if net != 0.0 else None
    labels: list[str] = []
    if share_level is not None and share is not None and contribution > 0.0 and share > share_level:
        labels.append(LABEL_DELISTING_DEPENDENT)
    run_symbols = set(run.symbols)
    links = tuple(
        (r.old_symbol, r.new_symbol, r.effective_ms)
        for r in renames.values()
        if r.old_symbol in run_symbols or (r.has_successor and r.new_symbol in run_symbols)
    )
    return DelistingSensitivity(
        forced_closes=tuple(reports),
        forced_closed_symbols=symbols,
        contribution_usd=contribution,
        net_usd=net,
        share_of_abs_net=share,
        net_without_usd=net - contribution,
        delisting_windows=_delisting_windows(run),
        renames_in_run=links,
        labels=tuple(labels),
    )


def _delisting_windows(run: RunArtifacts) -> tuple[DelistingWindowReport, ...]:
    if not run.delisting_windows:
        return ()
    by_symbol: dict[str, dict[str, object]] = {}
    for ev in run.delisting_windows:
        symbol = str(ev.get("symbol", ""))
        rec = by_symbol.setdefault(symbol, {"entries": 0, "exits": 0, "triggers": set(), "first": None})
        event = str(ev.get("event", ""))
        if event == "enter":
            rec["entries"] = int(str(rec["entries"])) + 1
            first = rec["first"]
            ts = ev.get("close_ms")
            if first is None and isinstance(ts, int):
                rec["first"] = ts
        elif event == "exit":
            rec["exits"] = int(str(rec["exits"])) + 1
        triggers = ev.get("triggers")
        if isinstance(triggers, list):
            trig = rec["triggers"]
            assert isinstance(trig, set)
            trig.update(str(t) for t in triggers)
    closes: dict[str, int] = {}
    for dec in run.load_decisions():
        if dec.get("source") == "delisting_window":
            s = str(dec.get("symbol", ""))
            closes[s] = closes.get(s, 0) + 1
    out = []
    for symbol in sorted(by_symbol):
        rec = by_symbol[symbol]
        trig = rec["triggers"]
        assert isinstance(trig, set)
        first = rec["first"]
        out.append(
            DelistingWindowReport(
                symbol=symbol,
                entries=int(str(rec["entries"])),
                exits=int(str(rec["exits"])),
                triggers=tuple(sorted(trig)),
                close_decisions=closes.get(symbol, 0),
                first_entry_ms=first if isinstance(first, int) else None,
            )
        )
    return tuple(out)


@dataclass(frozen=True, slots=True)
class E9Result:
    """The E9 kill of §8: ``share > level`` for a positive contribution, or ``net − contribution ≤ without_min``."""

    contribution_usd: float
    net_usd: float
    share_of_abs_net: float | None
    net_without_usd: float
    share_level: float
    without_level: float
    fires_share_rule: bool
    fires_without_rule: bool
    forced_closed_symbols: tuple[str, ...]

    @property
    def killed(self) -> bool:
        return self.fires_share_rule or self.fires_without_rule

    def to_dict(self) -> dict[str, object]:
        return {**asdict(self), "forced_closed_symbols": list(self.forced_closed_symbols), "killed": self.killed}


def e9_rule(s: DelistingSensitivity, *, share_max: float, without_min: float) -> E9Result:
    share = s.share_of_abs_net
    return E9Result(
        contribution_usd=s.contribution_usd,
        net_usd=s.net_usd,
        share_of_abs_net=share,
        net_without_usd=s.net_without_usd,
        share_level=share_max,
        without_level=without_min,
        # a negative contribution never fires the share rule (losing on a delisted name is not a dependence)
        fires_share_rule=s.contribution_usd > 0.0 and share is not None and share > share_max,
        fires_without_rule=bool(s.forced_closed_symbols) and s.net_without_usd <= without_min,
        forced_closed_symbols=s.forced_closed_symbols,
    )


# --------------------------------------------------------------------------------------
# market beta of the daily returns (§8 decomposition paragraph; analyze_run.py output (4))
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Regression:
    beta: float
    alpha_per_day: float
    r2: float
    observations: int

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class MarketBeta:
    versus_universe: Regression | None
    versus_reference: Regression | None
    reference_symbol: str
    long_leg_versus_universe: Regression | None
    short_leg_versus_universe: Regression | None

    def to_dict(self) -> dict[str, object]:
        return {
            "versus_universe": None if self.versus_universe is None else self.versus_universe.to_dict(),
            "versus_reference": None if self.versus_reference is None else self.versus_reference.to_dict(),
            "reference_symbol": self.reference_symbol,
            "long_leg_versus_universe": None
            if self.long_leg_versus_universe is None
            else self.long_leg_versus_universe.to_dict(),
            "short_leg_versus_universe": None
            if self.short_leg_versus_universe is None
            else self.short_leg_versus_universe.to_dict(),
        }


def _ols(y: Sequence[float], x: Sequence[float]) -> Regression | None:
    n = len(y)
    if n < 3:
        return None
    mx, my = math.fsum(x) / n, math.fsum(y) / n
    vx = math.fsum((xi - mx) ** 2 for xi in x)
    if vx == 0.0:
        return None
    b = math.fsum((xi - mx) * (yi - my) for xi, yi in zip(x, y, strict=True)) / vx
    a = my - b * mx
    ss_res = math.fsum((yi - a - b * xi) ** 2 for xi, yi in zip(x, y, strict=True))
    ss_tot = math.fsum((yi - my) ** 2 for yi in y)
    return Regression(b, a, 1.0 - ss_res / ss_tot if ss_tot > 0.0 else math.nan, n)


def market_beta(run: RunArtifacts, *, reference_symbol: str = "BTCUSDT") -> MarketBeta:
    """Daily returns between decision closes of the portfolio (and of each leg's price PnL) against the equal-weight
    return of the day's universe and against the reference symbol (``analyze_run.py`` output (4))."""
    decisions = [a for a in run.allocations if a.get("in_window")]
    if len(decisions) < 4:
        return MarketBeta(None, None, reference_symbol, None, None)
    equity_at = {int(t): float(e) for t, e in zip(run.close_times.tolist(), run.equity.tolist(), strict=True)}
    close_at: dict[str, dict[int, float]] = {}
    for r in run.per_bar:
        close_at.setdefault(r.symbol, {})[r.close_time_ms] = r.close_usd
    daily_leg = _daily_leg_price(run)
    rp: list[float] = []
    r_univ: list[float] = []
    r_ref: list[float] = []
    r_long: list[float] = []
    r_short: list[float] = []
    ref = close_at.get(reference_symbol, {})
    for a0, a1 in zip(decisions, decisions[1:], strict=False):
        t0, t1 = int(str(a0["decision_time_ms"])), int(str(a1["decision_time_ms"]))
        if t0 not in equity_at or t1 not in equity_at:
            continue
        e0 = equity_at[t0]
        universe = a0.get("universe")
        members = [str(s) for s in universe] if isinstance(universe, list) else []
        rs = [
            close_at[s][t1] / close_at[s][t0] - 1.0 for s in members if t0 in close_at.get(s, {}) and t1 in close_at[s]
        ]
        rp.append(equity_at[t1] / e0 - 1.0)
        r_univ.append(math.fsum(rs) / len(rs) if rs else 0.0)
        r_ref.append(ref[t1] / ref[t0] - 1.0 if t0 in ref and t1 in ref else 0.0)
        days = range(t0 // MS_PER_DAY + 1, t1 // MS_PER_DAY + 1)
        r_long.append(math.fsum(daily_leg.get(dd, (0.0, 0.0))[0] for dd in days) / e0)
        r_short.append(math.fsum(daily_leg.get(dd, (0.0, 0.0))[1] for dd in days) / e0)
    return MarketBeta(
        versus_universe=_ols(rp, r_univ) if any(r_univ) else None,
        versus_reference=_ols(rp, r_ref) if any(r_ref) else None,
        reference_symbol=reference_symbol,
        long_leg_versus_universe=_ols(r_long, r_univ) if any(r_long) and any(r_univ) else None,
        short_leg_versus_universe=_ols(r_short, r_univ) if any(r_short) and any(r_univ) else None,
    )


def _daily_leg_price(run: RunArtifacts) -> dict[int, tuple[float, float]]:
    """Price PnL per UTC day split by leg (the bar's leg), as the decomposition defines it."""
    fills_by: dict[tuple[str, int], list[tuple[float, float, float]]] = {}
    for f in run.fills:
        signed = 1.0 if f.side == "buy" else -1.0
        fills_by.setdefault((f.symbol, f.bar_open_ms), []).append((signed, f.quantity, f.price))
    out: dict[int, list[float]] = {}
    for symbol, rows in run.per_bar_by_symbol().items():
        q_prev, c_prev = 0.0, math.nan
        for r in rows:
            c, q = r.close_usd, r.position_quantity
            pnl = q_prev * (c - c_prev) if q_prev != 0.0 else 0.0
            for signed, qty, price in fills_by.get((symbol, r.close_time_ms - MS_PER_HOUR + 1), []):
                pnl += signed * qty * (c - price)
            leg = _leg_of(q, q_prev)
            if leg is not None:
                day = out.setdefault(r.close_time_ms // MS_PER_DAY, [0.0, 0.0])
                day[0 if leg == LONG else 1] += pnl
            q_prev, c_prev = q, c
    return {d: (v[0], v[1]) for d, v in out.items()}


def rows_of(per_bar: Sequence[PerBarRecord], symbol: str) -> list[PerBarRecord]:
    return [r for r in per_bar if r.symbol == symbol]


__all__ = [
    "CENT",
    "LABEL_CONCENTRATED",
    "LABEL_DELISTING_DEPENDENT",
    "LABEL_LONG_LEG_PRICE",
    "LABEL_REVERSAL",
    "NO_SUCCESSOR",
    "Concentration",
    "Decomposition",
    "DecompositionError",
    "DelistingSensitivity",
    "DelistingWindowReport",
    "E8Result",
    "E9Result",
    "ForcedCloseRecord",
    "ForcedCloseReport",
    "FullBookDays",
    "LegTotals",
    "MarketBeta",
    "OneSidedName",
    "Regression",
    "SymbolTotals",
    "TieOut",
    "closed_symbol_trades",
    "concentration",
    "decompose",
    "decomposition_labels",
    "delisting_sensitivity",
    "designed_leg_size",
    "e8_rule",
    "e9_rule",
    "expectancy_ratio_of_sums",
    "full_book_decision_days",
    "market_beta",
    "rows_of",
    "symbol_trades",
]
