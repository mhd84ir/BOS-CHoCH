"""Registry rows derived from the universe file for a symbol set (E-43; E-42 follow-up 2)."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from cts.core.time import month_bounds_ms
from cts.data.symbol_registry import SymbolRegistry
from cts.data.symbol_universe import build_universe, read_universe_csv, write_universe_csv
from cts.data.universe_registry import (
    UniverseRegistryError,
    contract_multiplier_from_name,
    derive_record,
    listed_window_from_row,
    registry_from_universe,
)


def _universe(tmp_path: Path) -> Path:
    """ACTIVEUSDT: klines and funding 2021-01 → 2026-09 (active); ENDEDUSDT: funding stops 2023-04 while klines
    continue to 2026-09 (placeholders); BTCUSDT: committed row wins; XSETTLED: a settled history."""
    klines = {
        "ACTIVEUSDT": {"2021-01": 1, "2026-09": 1},
        "ENDEDUSDT": {"2021-03": 1, "2023-04": 1, "2026-09": 1},
        "BTCUSDT": {"2020-01": 1, "2026-09": 1},
        "ICPUSDT_SETTLED": {"2021-05": 1, "2022-08": 1},
    }
    funding = {
        "ACTIVEUSDT": {"2021-01": 1, "2026-09": 1},
        "ENDEDUSDT": {"2021-03": 1, "2023-04": 1},
        "BTCUSDT": {"2020-01": 1, "2026-09": 1},
    }
    rows, _ = build_universe(klines, funding, listing_date="2026-10-18", exchange_info=None)
    return write_universe_csv(tmp_path / "universe.csv", rows, {"listing_date": "2026-10-18"})


def test_windows_follow_the_funding_files(tmp_path: Path) -> None:
    uni = read_universe_csv(_universe(tmp_path))
    active = uni.get("ACTIVEUSDT")
    assert listed_window_from_row(active) == (month_bounds_ms("2021-01")[0], None)
    ended = uni.get("ENDEDUSDT")
    assert listed_window_from_row(ended) == (month_bounds_ms("2021-03")[0], month_bounds_ms("2023-04")[1]), (
        "an ended symbol ends with its last funding month, not with the placeholder kline files"
    )
    rec = derive_record(ended, universe_source="universe.csv")
    assert rec.delisted_after_ms == month_bounds_ms("2023-04")[1] and rec.rename_history == ()
    assert "derived from universe.csv" in rec.source and rec.contract_multiplier == 1


def test_registry_for_a_set_prefers_committed_rows_and_refuses_unknown_or_settled(tmp_path: Path) -> None:
    uni = read_universe_csv(_universe(tmp_path))
    base = SymbolRegistry.load()
    reg = registry_from_universe(uni, ["ENDEDUSDT", "BTCUSDT", "ACTIVEUSDT"], base=base)
    assert reg.get("BTCUSDT") == base.get("BTCUSDT"), "the committed row wins"
    assert reg.get("ETHUSDT") == base.get("ETHUSDT"), "committed rows are kept"
    assert set(reg) == {"ACTIVEUSDT", "ENDEDUSDT", *base}  # every committed row is kept (E-46: five of them)
    assert reg.get("ACTIVEUSDT").permits_intent(month_bounds_ms("2025-01")[0], reduce_only=False)
    assert not reg.get("ENDEDUSDT").permits_intent(month_bounds_ms("2024-01")[0], reduce_only=False)
    assert reg.get("ENDEDUSDT").permits_intent(month_bounds_ms("2024-01")[0], reduce_only=True)
    with pytest.raises(UniverseRegistryError, match="NOPEUSDT"):
        registry_from_universe(uni, ["ACTIVEUSDT", "NOPEUSDT"], base=base)
    with pytest.raises(UniverseRegistryError, match="settled"):
        registry_from_universe(uni, ["ICPUSDT_SETTLED"])
    assert registry_from_universe(uni, ["ACTIVEUSDT"]).source_path == uni.source_path


@pytest.mark.parametrize(
    ("symbol", "multiplier"),
    [
        ("BTCUSDT", 1),
        ("1000SHIBUSDT", 1000),
        ("1000000MOGUSDT", 1_000_000),
        ("1MBABYDOGEUSDT", 1_000_000),
        ("1INCHUSDT", 1),
    ],
)
def test_contract_multiplier_from_name(symbol: str, multiplier: int) -> None:
    assert contract_multiplier_from_name(symbol) == Decimal(multiplier)


def test_real_universe_derives_a_row_for_every_union_symbol() -> None:
    """The committed universe file supports the whole E-42 union (no symbol is missing or settled)."""
    from cts.data.symbol_universe import read_symbol_list
    from cts.data.universe_screen import DEFAULT_SCREEN_PATH

    uni = read_universe_csv()
    union = read_symbol_list(DEFAULT_SCREEN_PATH)
    reg = registry_from_universe(uni, union, base=SymbolRegistry.load())
    assert all(s in reg for s in union) and len(union) == 237
    ended = [s for s in union if reg.get(s).delisted_after_ms is not None]
    assert 30 < len(ended) < len(union)
    assert reg.get("BTCUSDT").listed_from_ms == 1567965300000, "the committed BTCUSDT row is untouched"
