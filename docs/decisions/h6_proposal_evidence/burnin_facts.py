"""The data facts behind docs/decisions/h6_proposal.md §2: cross-sections on the burn-in, and no forward return.

Run from the repository root (the store is read, never written; nothing is registered, no strategy or harness
runs)::

    CTS_DATA_DIR=/path/to/data .venv/bin/python docs/decisions/h6_proposal_evidence/burnin_facts.py

**What this script may not do, and how that is enforced.** It opens the monthly silver partitions ``2020-01`` →
``2021-01`` of the 237-symbol union only (:data:`MONTHS`, ``config/universe_screen.json`` ``union``), so no file
holding a bar of the decision window (2021-02-01 →) or of the test split is ever opened, and it asserts on what it
read that no bar closes after 2021-01-31T23:59:59.999Z. **No statistic relates a signal known at a decision to a
return after that decision**: every number is a trailing cross-section at the decision (a rank, an overlap, a
trailing β, a trailing volatility of today's basket held fixed backwards) or an unconditional size (the mean
absolute return of BTC). There is no PnL, no Sharpe and no hit rate of any candidate, so nothing here estimates
any candidate's edge, and a candidate's burn-in grid has not been started by anything here.

Semantics are the runner's where it has them: the universe of ``cts/portfolio/universe.py`` (checked below against
H5's recorded counts), the 3-day funding per day of ``cts/strategies/carry.py::funding_rate_per_day``, the 21-1
return of ``cts/strategies/momentum.py``, the 30-day ``realised_volatility`` of ``cts/strategies/tsm.py``, the
legs of ``select_legs`` at quantile 20 % without a buffer. The scale factor differs on purpose: the allocator's
``BasketVolEstimator`` measures the realised return of *yesterday's* basket, which for a candidate would be its
PnL, so ``f`` here is the trailing 30-day volatility of **today's weights held fixed over the past 30 days** (an
approximation, checked on H5a against the recorded ``f``). β is the slope on BTCUSDT over the trailing 30 daily
returns, at least 20 pairs (``BetaEstimator``'s parameters, on close-to-close days).
"""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import polars as pl

MS_PER_DAY = 86_400_000
MONTHS = tuple(f"2020-{m:02d}" for m in range(1, 13)) + ("2021-01",)
BURN_IN_END_MS = int(datetime(2021, 1, 31, 23, 59, 59, tzinfo=UTC).timestamp() * 1000) + 999
FIRST_DAY_MS = int(datetime(2020, 1, 1, tzinfo=UTC).timestamp() * 1000)
N_DAYS = (BURN_IN_END_MS + 1 - FIRST_DAY_MS) // MS_PER_DAY
FIRST_DECISION = int((datetime(2020, 2, 1, tzinfo=UTC).timestamp() * 1000 - FIRST_DAY_MS) // MS_PER_DAY)
TOP_N, TRAILING_DAYS, MIN_HISTORY, MIN_OBS = 30, 30, 60, 20
QUANTILE = 0.2
VOL_DAYS = 30
SIGMA_TARGET = 0.05
COST_PER_SIDE = 0.0006  # taker 4 bp + slippage 2 bp, config/execution/h3_research.yaml
PARTICIPATION = 0.001

DATA_DIR = Path(os.environ.get("CTS_DATA_DIR", "data"))
SILVER = DATA_DIR / "silver" / "binance" / "futures_um"


def read_month(symbol: str, dataset: str, month: str, columns: Sequence[str]) -> pl.DataFrame | None:
    path = SILVER / symbol / dataset / month / "data.parquet"
    return pl.read_parquet(path, columns=list(columns)) if path.exists() else None


def load() -> tuple[list[str], dict[str, np.ndarray], list[tuple[np.ndarray, np.ndarray, np.ndarray]], np.ndarray]:
    """Daily close / quote volume / taker quote volume / bar count / fill-bar volume per symbol, funding, BTC hourly."""
    symbols = sorted(json.loads(Path("config/universe_screen.json").read_text())["union"])
    shape = (len(symbols), N_DAYS)
    daily = {k: np.full(shape, np.nan) for k in ("close", "qv", "taker", "fill_qv")}
    daily["bars"] = np.zeros(shape)
    funding: list[tuple[np.ndarray, np.ndarray, np.ndarray]] = []
    btc_hourly: list[float] = []
    opened = 0
    max_close = 0
    max_funding = 0
    for i, symbol in enumerate(symbols):
        frames = [
            frame
            for frame in (
                read_month(
                    symbol,
                    "klines/1h",
                    month,
                    ("open_time_ms", "close_time_ms", "close", "quote_volume", "taker_buy_quote_volume"),
                )
                for month in MONTHS
            )
            if frame is not None
        ]
        opened += len(frames)
        if frames:
            bars = pl.concat(frames).sort("open_time_ms")
            max_close = max(max_close, int(bars["close_time_ms"].max()))
            opens = bars["open_time_ms"].to_numpy()
            closes = bars["close"].cast(pl.Float64).to_numpy()
            volume = bars["quote_volume"].cast(pl.Float64).to_numpy()
            taker = bars["taker_buy_quote_volume"].cast(pl.Float64).to_numpy()
            days = ((opens - FIRST_DAY_MS) // MS_PER_DAY).astype(int)
            for d in np.unique(days):
                mask = days == d
                daily["close"][i, d] = closes[mask][-1]  # the last 1h bar of the UTC day
                daily["qv"][i, d] = volume[mask].sum()
                daily["taker"][i, d] = taker[mask].sum()
                daily["bars"][i, d] = mask.sum()
            fill = (opens - FIRST_DAY_MS) % MS_PER_DAY == 3_600_000  # the 01:00 bar: the decision's fill bar
            daily["fill_qv"][i, days[fill]] = volume[fill]
            if symbol == "BTCUSDT":
                btc_hourly = closes.tolist()
        rates = [
            frame
            for frame in (
                read_month(symbol, "fundingRate", month, ("funding_time_ms", "funding_rate", "funding_interval_hours"))
                for month in MONTHS
            )
            if frame is not None
        ]
        if rates:
            f = pl.concat(rates).sort("funding_time_ms")
            max_funding = max(max_funding, int(f["funding_time_ms"].max()))
            funding.append(
                (
                    f["funding_time_ms"].to_numpy(),
                    f["funding_rate"].cast(pl.Float64).to_numpy(),
                    f["funding_interval_hours"].to_numpy() * 3_600_000.0,
                )
            )
        else:
            funding.append((np.array([], dtype=np.int64), np.array([]), np.array([])))
    assert max_close <= BURN_IN_END_MS, "a bar after the burn-in was read"
    assert max_funding <= BURN_IN_END_MS, "a settlement after the burn-in was read"
    digest = hashlib.sha256()
    for path in sorted(SILVER.glob("*/klines/1h/*/data.parquet")) + sorted(SILVER.glob("*/fundingRate/*/data.parquet")):
        if path.parent.name in MONTHS and path.parents[3 if "klines" in path.parts else 2].name in symbols:
            digest.update(path.read_bytes())
    print(f"opened {opened} kline partitions of {len(symbols)} symbols, months {MONTHS[0]} … {MONTHS[-1]}")
    print(f"sha-256 over the opened kline and funding partitions, sorted: {digest.hexdigest()}")
    print(f"latest bar close read {datetime.fromtimestamp(max_close / 1000, UTC).isoformat()} (≤ the burn-in's end)")
    return symbols, daily, funding, np.asarray(btc_hourly)


def universe_on(d: int, top_n: int, qv: np.ndarray, symbols: Sequence[str]) -> list[int]:
    """``cts/portfolio/universe.py`` for decision day ``d``: the measure is the median over d − 30 … d − 1."""
    observed = ~np.isnan(qv[:, :d])
    window = qv[:, max(0, d - TRAILING_DAYS) : d]
    candidates: list[tuple[float, str, int]] = []
    for i in range(qv.shape[0]):
        if not observed[i, d - 1] or observed[i].sum() < MIN_HISTORY:
            continue
        values = window[i][~np.isnan(window[i])]
        if values.size < MIN_OBS:
            continue
        measure = float(np.median(values))
        if measure > 0.0:
            candidates.append((-measure, symbols[i], i))
    return [i for _, _, i in sorted(candidates)[:top_n]]


def realised_vol(close: np.ndarray, d: int) -> float:
    """30 returns between the 31 closes of d − 31 … d − 1, sample sd × √365; a missing day means none."""
    c = close[d - VOL_DAYS - 1 : d]
    if c.size < VOL_DAYS + 1 or np.isnan(c).any() or (c <= 0.0).any():
        return float("nan")
    s = float(np.std(c[1:] / c[:-1] - 1.0, ddof=1))
    return s * np.sqrt(365.0) if s > 0.0 else float("nan")


def legs(names: Sequence[int], values: dict[int, float], symbols: Sequence[str]) -> tuple[set[int], set[int], int]:
    """``(lowest k, highest k, k)`` at the 20 % quantile among the names with a value; ties by name."""
    ranked = sorted((n for n in names if n in values and np.isfinite(values[n])), key=lambda n: (values[n], symbols[n]))
    k = int(len(ranked) * QUANTILE)
    return set(ranked[:k]), set(ranked[-k:]) if k else set(), k


def spearman(a: np.ndarray, b: np.ndarray) -> float:
    ra, rb = np.argsort(np.argsort(a)).astype(float), np.argsort(np.argsort(b)).astype(float)
    return float(np.corrcoef(ra, rb)[0, 1])


def trailing_returns(close: np.ndarray, d: int, days: int = VOL_DAYS) -> np.ndarray:
    """The daily returns of d − days … d − 1, one row per symbol, NaN where a close is missing."""
    c = close[:, d - days - 1 : d]
    return c[:, 1:] / c[:, :-1] - 1.0


def basket_vol(weights: dict[int, float], returns: np.ndarray) -> float:
    """The trailing volatility of today's unit-gross basket held fixed backwards (a missing return contributes 0)."""
    series = np.zeros(returns.shape[1])
    for i, w in weights.items():
        series += w * np.nan_to_num(returns[i])
    s = float(np.std(series, ddof=1))
    return s * np.sqrt(365.0)


def betas(returns: np.ndarray, btc: int) -> np.ndarray:
    """The OLS slope on BTC over the trailing window, per symbol; 1 below 20 pairs (fail closed, as the allocator)."""
    x = returns[btc]
    out = np.ones(returns.shape[0])
    for i in range(returns.shape[0]):
        y = returns[i]
        ok = ~np.isnan(y) & ~np.isnan(x)
        if ok.sum() >= 20 and np.var(x[ok]) > 0.0:
            out[i] = float(np.cov(x[ok], y[ok], ddof=1)[0, 1] / np.var(x[ok], ddof=1))
    return out


def book(low: set[int], high: set[int]) -> dict[int, float]:
    """Long the low-signal leg, short the high-signal leg, dollar-neutral, unit gross (the sign only matters to β)."""
    if not low or not high:
        return {}
    return {**{i: 0.5 / len(low) for i in low}, **{i: -0.5 / len(high) for i in high}}


def main() -> None:
    symbols, daily, funding, btc_hourly = load()
    btc = symbols.index("BTCUSDT")
    eth = symbols.index("ETHUSDT")
    close, qv, taker, fill_qv = daily["close"], daily["qv"], daily["taker"], daily["fill_qv"]

    print("\n(0) the check: the universe rule against H5's recorded counts (outputs_e55.txt (B), (D))")
    universes = {d: universe_on(d, TOP_N, qv, symbols) for d in range(FIRST_DECISION, N_DAYS)}
    sizes = np.array([len(universes[d]) for d in sorted(universes)])
    full_days = [d for d in sorted(universes) if len(universes[d]) == TOP_N]
    first_full = datetime.fromtimestamp((FIRST_DAY_MS + full_days[0] * MS_PER_DAY) / 1000, UTC).date()
    print(
        f"    decisions {sizes.size}; universe mean {sizes.mean():.1f}, range "
        f"{sizes.min()}–{sizes.max()}; at top_n 30 on "
        f"{len(full_days)} decisions, the first {first_full} (recorded: 366, 23.1, 0–30, 156, 2020-08-29)"
    )
    print(f"    the facts below use those {len(full_days)} full-universe decisions unless stated")

    def signal_values(d: int, names: Sequence[int]) -> dict[str, dict[int, float]]:
        close_ms = FIRST_DAY_MS + d * MS_PER_DAY + 3_600_000 - 1
        out: dict[str, dict[int, float]] = {
            k: {} for k in ("vol", "fund", "mom", "rev7", "rev1", "volume", "taker1", "taker7")
        }
        for i in names:
            out["vol"][i] = realised_vol(close[i], d)
            times, rates, intervals = funding[i]
            mask = (times > close_ms - 3 * MS_PER_DAY) & (times <= close_ms)
            if mask.any():
                out["fund"][i] = float(rates[mask].sum() * MS_PER_DAY / intervals[mask].sum())
            c = close[i]
            if not np.isnan(c[d - 2]) and d >= 23 and not np.isnan(c[d - 23]) and c[d - 23] > 0.0:
                out["mom"][i] = float(c[d - 2] / c[d - 23] - 1.0)
            if d >= 8 and not np.isnan(c[d - 1]) and not np.isnan(c[d - 8]) and c[d - 8] > 0.0:
                out["rev7"][i] = float(c[d - 1] / c[d - 8] - 1.0)
            if not np.isnan(c[d - 1]) and not np.isnan(c[d - 2]) and c[d - 2] > 0.0:
                out["rev1"][i] = float(c[d - 1] / c[d - 2] - 1.0)
            window = qv[i, d - TRAILING_DAYS : d]
            out["volume"][i] = float(np.median(window[~np.isnan(window)]))
            if qv[i, d - 1] > 0.0:
                out["taker1"][i] = float(taker[i, d - 1] / qv[i, d - 1])
            q7, t7 = qv[i, d - 7 : d], taker[i, d - 7 : d]
            ok = ~np.isnan(q7)
            if ok.sum() == 7 and q7[ok].sum() > 0.0:
                out["taker7"][i] = float(t7[ok].sum() / q7[ok].sum())
        return out

    signals = {d: signal_values(d, universes[d]) for d in full_days}

    # ---- (1) betting against volatility: the overlap with the funding ranks (the fifth proposal's "unknown degree")
    print(
        "\n(1) the highest-volatility names against the highest-funding names (30-day σ̂ vs H3's 3-day funding per day)"
    )
    overlap_hh, overlap_ll, overlap_hl, chance, rho = [], [], [], [], []
    spread = []
    for d in full_days:
        s = signals[d]
        low_v, high_v, k = legs(universes[d], s["vol"], symbols)
        low_f, high_f, k_f = legs(universes[d], s["fund"], symbols)
        if not k or not k_f:
            continue
        overlap_hh.append(len(high_v & high_f))
        overlap_ll.append(len(low_v & low_f))
        overlap_hl.append(len(high_v & low_f))
        chance.append(k * k_f / len(universes[d]))
        common = [i for i in universes[d] if i in s["fund"] and np.isfinite(s["vol"].get(i, np.nan))]
        rho.append(spearman(np.array([s["vol"][i] for i in common]), np.array([s["fund"][i] for i in common])))
        f_low = [s["fund"][i] for i in low_v if i in s["fund"]]
        f_high = [s["fund"][i] for i in high_v if i in s["fund"]]
        if f_low and f_high:
            spread.append(float(np.mean(f_high) - np.mean(f_low)))
    print(
        f"    of the 6 names of H3's short leg, in the high-σ̂ leg: mean {np.mean(overlap_hh):.2f} (chance "
        f"{np.mean(chance):.2f}); of H3's long leg, in the low-σ̂ leg: mean "
        f"{np.mean(overlap_ll):.2f}; high-σ̂ leg in H3's "
        f"long leg: mean {np.mean(overlap_hl):.2f}"
    )
    rho_arr = np.array(rho)
    print(
        f"    Spearman ρ(σ̂, funding per day) across the universe: mean {rho_arr.mean():.3f}, positive on "
        f"{(rho_arr > 0).mean():.1%} of decisions, quartiles {np.quantile(rho_arr, 0.25):.3f} / "
        f"{np.quantile(rho_arr, 0.75):.3f}"
    )
    print(
        f"    the funding spread (high-σ̂ leg − low-σ̂ leg, trailing 3-day rate per day): mean {np.mean(spread):.5f}, "
        f"i.e. {0.5 * np.mean(spread) * 365:.1%} of unit gross per year on a long-low / short-high book"
    )

    # ---- (2) the same book's market exposure, its scale factor, its names
    print(
        "\n(2) the long-low-σ̂ / short-high-σ̂ book: leg names, trailing β, ex-ante scale factor, BTC-equivalent exposure"
    )
    net_beta, low_beta, high_beta, f_values, btc_eq, btc_in_low, eth_in_low, bab_net, bab_f = (
        [],
        [],
        [],
        [],
        [],
        0,
        0,
        [],
        [],
    )
    leg_counts_low: dict[int, int] = {}
    leg_counts_high: dict[int, int] = {}
    for d in full_days:
        r = trailing_returns(close, d)
        b = betas(r, btc)
        low, high, _ = legs(universes[d], signals[d]["vol"], symbols)
        w = book(low, high)
        low_beta.append(float(np.mean([b[i] for i in low])))
        high_beta.append(float(np.mean([b[i] for i in high])))
        beta = sum(w[i] * b[i] for i in w)
        net_beta.append(beta)
        sigma = basket_vol(w, r)
        f = min(1.0, SIGMA_TARGET / sigma)
        f_values.append(f)
        btc_eq.append(abs(beta) * f)
        btc_in_low += btc in low
        eth_in_low += eth in low
        for i in low:
            leg_counts_low[i] = leg_counts_low.get(i, 0) + 1
        for i in high:
            leg_counts_high[i] = leg_counts_high.get(i, 0) + 1
        g_low = high_beta[-1] / (low_beta[-1] + high_beta[-1])
        w_bab = {**{i: g_low / len(low) for i in low}, **{i: -(1.0 - g_low) / len(high) for i in high}}
        bab_net.append(2.0 * g_low - 1.0)
        bab_f.append(min(1.0, SIGMA_TARGET / basket_vol(w_bab, r)))
    n_full = len(full_days)
    print(
        f"    BTCUSDT in the low-σ̂ leg on {btc_in_low / n_full:.1%} of decisions, ETHUSDT on "
        f"{eth_in_low / n_full:.1%}; the "
        "names most often in each leg:"
    )
    for label, counts in (("low-σ̂", leg_counts_low), ("high-σ̂", leg_counts_high)):
        top = sorted(counts.items(), key=lambda kv: (-kv[1], symbols[kv[0]]))[:8]
        print(f"      {label}: " + ", ".join(f"{symbols[i]} {c / n_full:.0%}" for i, c in top))
    print(
        f"    trailing β on BTC: low-σ̂ leg mean {np.mean(low_beta):.2f}, high-σ̂ leg mean {np.mean(high_beta):.2f}; the "
        f"dollar-neutral book's Σwβ mean {np.mean(net_beta):.3f}, range {min(net_beta):.3f} … {max(net_beta):.3f}"
    )
    eq = np.array(btc_eq)
    print(
        f"    ex-ante scale factor f mean {np.mean(f_values):.3f} (σ_target 5 %); |Σwβ| × f mean {eq.mean():.3f}, max "
        f"{eq.max():.3f}; above the 10 % BTC-equivalent cap of §7.4 on {(eq > 0.10).mean():.1%} of decisions"
    )
    f_bav = float(np.mean(f_values))
    print(
        f"    per name at 12 names: {f_bav * 10_000 / 12:.0f} USD at the 10,000 USD scale, "
        f"{f_bav * 100_000 / 12:.0f} USD at 100,000 USD (minimums 50 USDT BTC, 20 USDT ETH and "
        "others, 5 USDT the rest; the "
        "rebalance threshold 10 USD)"
    )
    print(
        f"    the β-balanced book (legs scaled so that Σwβ = 0 on trailing β): long leg's share of gross mean "
        f"{0.5 + np.mean(bab_net) / 2:.3f}, target net mean {np.mean(bab_net):+.3f} of gross, ex-ante f mean "
        f"{np.mean(bab_f):.3f}"
    )

    # ---- (3) turnover of the legs per signal: the cost arithmetic of the fifth proposal's reversal row, measured
    print("\n(3) the share of each leg replaced per decision, q, and what it costs (no price outcome is read)")
    print(
        "    cost of a full replacement of both legs: 2 × q × gross traded per day at 6 bp per side "
        "= 43.8 % × q of gross "
        "per year; Sharpe drag ≈ 43.8 % × q × f / 5 %; E2 kills at a gross − net gap above 0.5"
    )
    print("    signal                         | q      | ex-ante f | drag on Sharpe (q and f alone; a floor) ")
    rows: tuple[tuple[str, str], ...] = (
        ("30-day σ̂ (betting against volatility)", "vol"),
        ("30-day median quote volume", "volume"),
        ("3-day funding (H3a, reference)", "fund"),
        ("21-1 return (H4a, reference)", "mom"),
        ("7-day return (weekly reversal)", "rev7"),
        ("1-day return (daily reversal)", "rev1"),
        ("7-day taker-buy share", "taker7"),
        ("1-day taker-buy share", "taker1"),
    )
    for label, key in rows:
        q_values: list[float] = []
        fs: list[float] = []
        prev_low: set[int] | None = None
        prev_high: set[int] | None = None
        for d in full_days:
            low, high, k = legs(universes[d], signals[d][key], symbols)
            if not k:
                prev_low = prev_high = None
                continue
            if prev_low is not None and prev_high is not None and d - 1 in signals:
                q_values.append((len(low - prev_low) + len(high - prev_high)) / (2.0 * k))
            prev_low, prev_high = low, high
            sigma = basket_vol(book(low, high), trailing_returns(close, d))
            fs.append(min(1.0, SIGMA_TARGET / sigma))
        q, f = float(np.mean(q_values)), float(np.mean(fs))
        drag = 0.438 * q * f / SIGMA_TARGET
        print(f"    {label:38s} | {q:6.3f} | {f:9.3f} | {drag:5.2f}")

    # ---- (4) the volume ranks: the mirror of (1) and the capacity at the participation cap
    print("\n(4) the low-volume leg against the high-σ̂ leg, and the fill bar's capacity at the 0.1 % participation cap")
    overlap_lv_hv, overlap_hv_lv, rho_vv = [], [], []
    cap_low: list[float] = []
    cap_high: list[float] = []
    for d in full_days:
        s = signals[d]
        low_q, high_q, _ = legs(universes[d], s["volume"], symbols)
        low_v, high_v, _ = legs(universes[d], s["vol"], symbols)
        overlap_lv_hv.append(len(low_q & high_v))
        overlap_hv_lv.append(len(high_q & low_v))
        names = [i for i in universes[d] if np.isfinite(s["vol"].get(i, np.nan))]
        rho_vv.append(spearman(np.array([s["vol"][i] for i in names]), np.array([s["volume"][i] for i in names])))
        cap_low += [PARTICIPATION * fill_qv[i, d] for i in low_q if not np.isnan(fill_qv[i, d])]
        cap_high += [PARTICIPATION * fill_qv[i, d] for i in high_q if not np.isnan(fill_qv[i, d])]
    print(
        f"    of the 6 lowest-volume names, in the high-σ̂ leg: mean {np.mean(overlap_lv_hv):.2f}; of "
        "the 6 highest-volume "
        f"names, in the low-σ̂ leg: mean {np.mean(overlap_hv_lv):.2f}; Spearman ρ(σ̂, volume) mean {np.mean(rho_vv):.3f}"
    )
    print(
        f"    the 01:00 fill bar at the 0.1 % cap, median per name: {np.median(cap_low):,.0f} USD for "
        "the 6 lowest-volume "
        f"names, {np.median(cap_high):,.0f} USD for the 6 highest (the union holds ranks to about 40 "
        "only: DATA_NOTES §7)"
    )

    # ---- (5) the unconditional size of BTC's move: the arithmetic of the lead-lag row
    print("\n(5) BTC's unconditional move, and the slope a BTC-leads-alts rule must clear (no alt return is read)")
    hourly = np.abs(btc_hourly[1:] / btc_hourly[:-1] - 1.0)
    c = close[btc]
    days_ok = c[~np.isnan(c)]
    day_abs = np.abs(days_ok[1:] / days_ok[:-1] - 1.0)
    print(
        f"    mean |hourly return| {hourly.mean():.4%} over {hourly.size} hours; mean |daily return| "
        f"{day_abs.mean():.3%}"
    )
    hourly_cost = 0.5 * 2.0 * COST_PER_SIDE  # a sign flip on half the bars trades twice the gross at 6 bp per side
    print(
        "    a rule holding the alts on the sign of BTC's last hour flips on about half the bars: "
        f"{hourly_cost:.2%} of "
        f"gross per hour, {hourly_cost * 8760:.0%} of gross per year; break-even slope of the next "
        "alt hour on BTC's last "
        f"hour {hourly_cost / hourly.mean():.2f}"
    )
    daily_cost = 0.5 * 2.0 * COST_PER_SIDE
    print(
        f"    the same on the daily decision: {daily_cost:.2%} of gross per day, "
        f"{daily_cost * 365:.1%} of gross per year; "
        f"break-even slope {daily_cost / day_abs.mean():.3f}"
    )

    # ---- (6) what the store holds that no strategy has read
    print(
        "\n(6) the taker columns on the burn-in (`taker_buy_quote_volume`, no strategy reads it: grep cts/strategies)"
    )
    ok = ~np.isnan(qv) & (qv > 0.0)
    share = taker[ok] / qv[ok]
    print(
        f"    symbol-days with volume {ok.sum():,}; taker share of quote volume mean {share.mean():.3f}, p5 "
        f"{np.quantile(share, 0.05):.3f}, p95 {np.quantile(share, 0.95):.3f}; zero on {(share == 0.0).mean():.2%}"
    )

    # ---- (6b) is the taker share a disguise, and is the low-σ̂ book? Trailing cross-sections only
    print("\n(6b) rank relations at the decision, trailing only (is a candidate's signal another family's signal?)")
    pairs: tuple[tuple[str, str, str], ...] = (
        ("7-day taker share", "taker7", "fund"),
        ("7-day taker share", "taker7", "mom"),
        ("7-day taker share", "taker7", "rev7"),
        ("7-day taker share", "taker7", "vol"),
        ("30-day σ̂", "vol", "mom"),
        ("30-day σ̂", "vol", "rev7"),
    )
    names_of = {"fund": "3-day funding", "mom": "21-1 return", "rev7": "the 7-day return itself", "vol": "30-day σ̂"}
    for label, a, b in pairs:
        rhos, same_high, same_low, chances = [], [], [], []
        for d in full_days:
            s = signals[d]
            common = [
                i for i in universes[d] if i in s[a] and i in s[b] and np.isfinite(s[a][i]) and np.isfinite(s[b][i])
            ]
            if len(common) < 10:
                continue
            rhos.append(spearman(np.array([s[a][i] for i in common]), np.array([s[b][i] for i in common])))
            low_a, high_a, k_a = legs(common, s[a], symbols)
            low_b, high_b, k_b = legs(common, s[b], symbols)
            same_high.append(len(high_a & high_b))
            same_low.append(len(low_a & low_b))
            chances.append(k_a * k_b / len(common))
        print(
            f"    {label} vs {names_of[b]}: Spearman ρ mean {np.mean(rhos):+.3f}; top legs share "
            f"{np.mean(same_high):.2f} "
            f"names, bottom legs {np.mean(same_low):.2f} (chance {np.mean(chances):.2f})"
        )

    # ---- (6c) neighbouring grid points: how much of the book two neighbours share (signal only, no result)
    print("\n(6c) what neighbouring grid points share, by the step between them (signal only; no run, no Sharpe)")

    def same_sign_share(l1: int, l2: int) -> float:
        shares = []
        for d in full_days:
            agree = total = 0
            for i in universes[d]:
                c = close[i]
                if d - 2 - max(l1, l2) < 0 or np.isnan(c[d - 2]) or np.isnan(c[d - 2 - l1]) or np.isnan(c[d - 2 - l2]):
                    continue
                total += 1
                agree += (c[d - 2] > c[d - 2 - l1]) == (c[d - 2] > c[d - 2 - l2])
            if total:
                shares.append(agree / total)
        return float(np.mean(shares))

    print("    the sign of the trailing return per name (H5's signal), the share of universe names on the same side:")
    for l1, l2 in ((7, 14), (14, 28), (10, 14), (14, 20), (20, 28)):
        print(
            f"      {l1:2d} vs {l2:2d} days (×{l2 / l1:.2f}; iid signal correlation √(L1/L2) = "
            f"{np.sqrt(l1 / l2):.2f}): {same_sign_share(l1, l2):.3f}"
        )

    def leg_share(values_of: Callable[[int, int], dict[int, float]], a: int, b: int) -> float:
        shares = []
        for d in full_days:
            low_a, high_a, k_a = legs(universes[d], values_of(d, a), symbols)
            low_b, high_b, k_b = legs(universes[d], values_of(d, b), symbols)
            if k_a and k_b:
                shares.append((len(low_a & low_b) + len(high_a & high_b)) / (2.0 * min(k_a, k_b)))
        return float(np.mean(shares))

    def vol_at(d: int, days: int) -> dict[int, float]:
        out: dict[int, float] = {}
        for i in universes[d]:
            c = close[i][d - days - 1 : d]
            if c.size == days + 1 and not np.isnan(c).any() and (c > 0.0).all():
                out[i] = float(np.std(c[1:] / c[:-1] - 1.0, ddof=1))
        return out

    def taker_at(d: int, days: int) -> dict[int, float]:
        out: dict[int, float] = {}
        for i in universes[d]:
            q, t = qv[i, d - days : d], taker[i, d - days : d]
            if q.size == days and not np.isnan(q).any() and q.sum() > 0.0:
                out[i] = float(t.sum() / q.sum())
        return out

    print("    the share of the legs (20 % quantile, top_n 30) two lookbacks hold in common:")
    for l1, l2 in ((15, 30), (30, 60), (15, 21), (21, 30), (30, 42), (42, 60)):
        print(f"      σ̂ {l1:2d} vs {l2:2d} days (×{l2 / l1:.2f}): {leg_share(vol_at, l1, l2):.3f}")
    for l1, l2 in ((3, 7), (7, 14), (5, 7), (7, 10), (10, 14)):
        print(f"      taker share {l1:2d} vs {l2:2d} days (×{l2 / l1:.2f}): {leg_share(taker_at, l1, l2):.3f}")

    def top_n_share(n1: int, n2: int) -> float:
        shares = []
        for d in full_days:
            u1, u2 = universe_on(d, n1, qv, symbols), universe_on(d, n2, qv, symbols)
            v = {i: x for i, x in vol_at(d, VOL_DAYS).items()}
            for i in set(u1) | set(u2):
                v.setdefault(i, realised_vol(close[i], d))
            low_1, high_1, k1 = legs(u1, v, symbols)
            low_2, high_2, k2 = legs(u2, v, symbols)
            if k1 and k2:
                shares.append((len(low_1 & low_2) + len(high_1 & high_2)) / (2.0 * min(k1, k2)))
        return float(np.mean(shares))

    print("    the share of the σ̂ legs (of the smaller leg) two top_n hold in common, 30-day σ̂:")
    for n1, n2 in ((20, 30), (30, 40), (24, 30), (30, 36)):
        print(f"      top_n {n1} vs {n2}: {top_n_share(n1, n2):.3f}")

    # ---- (7) the check of the ex-ante scale factor, and the burn-in's market path
    print("\n(7) the check of the approximation: H5a's weights on 2020H2, ex-ante f against the recorded 0.112")
    start_h2 = int((datetime(2020, 7, 1, tzinfo=UTC).timestamp() * 1000 - FIRST_DAY_MS) // MS_PER_DAY)
    end_h2 = int((datetime(2020, 12, 31, tzinfo=UTC).timestamp() * 1000 - FIRST_DAY_MS) // MS_PER_DAY)
    h5a_f: list[float] = []
    for d in range(start_h2, end_h2 + 1):
        names = universes[d]
        weights: dict[int, float] = {}
        for i in names:
            c = close[i]
            sigma = realised_vol(c, d)
            if np.isnan(sigma) or np.isnan(c[d - 2]) or np.isnan(c[d - 23]) or c[d - 23] <= 0.0:
                continue
            r = c[d - 2] / c[d - 23] - 1.0
            if r != 0.0:
                weights[i] = float(np.sign(r)) / sigma
        gross = sum(abs(w) for w in weights.values())
        if not gross:
            continue
        unit = {i: w / gross for i, w in weights.items()}
        h5a_f.append(min(1.0, SIGMA_TARGET / basket_vol(unit, trailing_returns(close, d))))
    print(
        f"    ex-ante f mean {np.mean(h5a_f):.3f} over {len(h5a_f)} decisions (recorded: "
        "outputs_e55.txt (E), f mean 0.112)"
    )
    h4a_f: list[float] = []
    for d in range(start_h2, end_h2 + 1):
        mom = {}
        for i in universes[d]:
            c = close[i]
            if not np.isnan(c[d - 2]) and not np.isnan(c[d - 23]) and c[d - 23] > 0.0:
                mom[i] = float(c[d - 2] / c[d - 23] - 1.0)
        low, high, k = legs(universes[d], mom, symbols)
        if k:
            h4a_f.append(min(1.0, SIGMA_TARGET / basket_vol(book(low, high), trailing_returns(close, d))))
    print(
        f"    the same for H4a's legs: ex-ante f mean {np.mean(h4a_f):.3f} over {len(h4a_f)} decisions (recorded: "
        "outputs_e52.txt, f mean 0.126): the approximation is close for a hedged book and high for "
        "H5a's directional one"
    )
    first, last = close[btc, FIRST_DECISION - 1], close[btc, N_DAYS - 1]
    print(
        f"    BTCUSDT close 2020-01-31 {first:,.2f}, close 2021-01-31 {last:,.2f}: "
        f"{last / first - 1.0:+.0%} over the burn-in "
        "(the path, not a result of any rule)"
    )


if __name__ == "__main__":
    main()
