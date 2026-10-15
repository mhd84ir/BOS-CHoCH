"""Symbol registry and its enforcement in the loader (plan task E-09b; matrix row "Symbol delisting").

The risk-engine side (E-15) is not built yet; ``SymbolRecord.permits_intent`` is the predicate it will
call, and the two risk tests below pin its semantics so E-15 only has to wire it in.
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import polars as pl
import pytest

from cts.core.time import parse_utc
from cts.data.binance_vision import Dataset, read_zip_csv
from cts.data.bronze import klines_to_bronze
from cts.data.loader import DataIntegrityError, SilverStore
from cts.data.silver import build_silver_klines, write_silver_by_month
from cts.data.symbol_registry import (
    DEFAULT_REGISTRY_PATH,
    SymbolNotListedError,
    SymbolRecord,
    SymbolRegistry,
    SymbolRegistryError,
    UnknownSymbolError,
)

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "vision"
HEADER = "symbol,exchange,listed_from_ms,delisted_after_ms,contract_multiplier,rename_history,source\n"

# synthetic delisting fixture: FOOUSDT traded 2025-03-01 00:00 → 2025-03-01 23:59:59.999 UTC
FOO_LISTED = parse_utc("2025-03-01")
FOO_DELISTED = parse_utc("2025-03-02") - 1
FOO_CSV = (
    HEADER + f"FOOUSDT,binance_futures_um,{FOO_LISTED},{FOO_DELISTED},1,,synthetic delisting fixture\n"
    "BARUSDT,binance_futures_um,1700000000000,,1000,1000BAR->BARUSDT@1710000000000,synthetic rename fixture\n"
)


@pytest.fixture
def synthetic_registry(tmp_path: Path) -> SymbolRegistry:
    path = tmp_path / "registry.csv"
    path.write_text(FOO_CSV)
    return SymbolRegistry.load(path)


class TestCommittedRegistry:
    def test_btc_and_eth_entries_with_sources(self) -> None:
        reg = SymbolRegistry.load()
        assert reg.source_path == DEFAULT_REGISTRY_PATH and set(reg) == {"BTCUSDT", "ETHUSDT"}
        btc, eth = reg.get("BTCUSDT"), reg.get("ETHUSDT")
        assert btc.listed_from_ms == 1_567_965_300_000  # onboardDate 2019-09-08T17:55:00Z
        assert eth.listed_from_ms == 1_574_840_700_000  # onboardDate 2019-11-27T07:45:00Z
        assert btc.delisted_after_ms is None and eth.delisted_after_ms is None
        assert btc.contract_multiplier == Decimal(1) and eth.contract_multiplier == Decimal(1)
        assert "exchangeInfo" in btc.source and "exchangeInfo" in eth.source
        assert btc.rename_history == () and btc.exchange == "binance_futures_um"
        assert btc.is_listed_at(parse_utc("2020-02-01")) and not btc.is_listed_at(parse_utc("2019-01-01"))
        assert "BTCUSDT" in reg and "DOGEUSDT" not in reg and len(reg) == 2

    def test_unknown_symbol_fails_closed(self) -> None:
        with pytest.raises(UnknownSymbolError):
            SymbolRegistry.load().get("DOGEUSDT")


class TestParsing:
    def test_synthetic_fixture(self, synthetic_registry: SymbolRegistry) -> None:
        foo = synthetic_registry.get("FOOUSDT")
        assert foo.listed_window == (FOO_LISTED, FOO_DELISTED)
        assert foo.is_listed_at(FOO_LISTED) and foo.is_listed_at(FOO_DELISTED)
        assert not foo.is_listed_at(FOO_LISTED - 1) and not foo.is_listed_at(FOO_DELISTED + 1)
        assert foo.is_delisted_at(FOO_DELISTED + 1) and not foo.is_delisted_at(FOO_DELISTED)
        bar = synthetic_registry.get("BARUSDT")
        assert bar.contract_multiplier == Decimal(1000)
        assert [(r.old_symbol, r.new_symbol, r.effective_ms) for r in bar.rename_history] == [
            ("1000BAR", "BARUSDT", 1_710_000_000_000)
        ]

    @pytest.mark.parametrize(
        ("row", "match"),
        [
            ("X,e,notanumber,,1,,src", "listed_from_ms"),
            ("X,e,10,5,1,,src", "precedes"),
            ("X,e,10,,0,,src", "multiplier"),
            ("X,e,10,,1,,", "source"),
            ("X,e,10,,1,A->B,src", "rename_history"),
            ("X,e,10,,1,A->B@5;C->D@3,src", "oldest first"),
        ],
    )
    def test_malformed_rows(self, tmp_path: Path, row: str, match: str) -> None:
        path = tmp_path / "bad.csv"
        path.write_text(HEADER + row + "\n")
        with pytest.raises(SymbolRegistryError, match=match):
            SymbolRegistry.load(path)

    def test_bad_header_duplicate_and_missing_file(self, tmp_path: Path) -> None:
        path = tmp_path / "bad.csv"
        path.write_text("symbol,exchange\nX,e\n")
        with pytest.raises(SymbolRegistryError, match="header"):
            SymbolRegistry.load(path)
        path.write_text(HEADER + "X,e,1,,1,,s\nX,e,2,,1,,s\n")
        with pytest.raises(SymbolRegistryError, match="duplicate"):
            SymbolRegistry.load(path)
        with pytest.raises(SymbolRegistryError, match="cannot read"):
            SymbolRegistry.load(tmp_path / "missing.csv")


class TestLoaderEnforcement:
    @pytest.fixture
    def foo_store(self, tmp_path: Path, synthetic_registry: SymbolRegistry) -> SilverStore:
        # silver for FOOUSDT built from the 2025-03 sample (39 rows, 2025-03-01 00:00 → 03-02 15:00), i.e. it
        # extends past FOO's delisting at the end of 2025-03-01
        payload = read_zip_csv(FIXTURES / "BTCUSDT-1h-2025-03.zip")
        bronze = klines_to_bronze(payload, symbol="FOOUSDT", dataset=Dataset.KLINES, interval="1h", ingested_utc="t")
        silver = build_silver_klines(bronze, interval="1h")
        write_silver_by_month(silver, tmp_path / "data", symbol="FOOUSDT", dataset=Dataset.KLINES, interval="1h")
        return SilverStore(tmp_path / "data", registry=synthetic_registry)

    def test_loader_rejects_bars_outside_listed_window(self, foo_store: SilverStore) -> None:
        with pytest.raises(SymbolNotListedError, match="outside the listed window"):
            foo_store.bars("FOOUSDT", "1h", FOO_LISTED, parse_utc("2025-03-02T23:59:59.999Z"))
        with pytest.raises(SymbolNotListedError):
            foo_store.bars("FOOUSDT", "1h", FOO_LISTED - 3_600_000, FOO_DELISTED)
        with pytest.raises(UnknownSymbolError):
            foo_store.bars("BTCUSDT", "1h", FOO_LISTED, FOO_DELISTED)  # not in the synthetic registry

    def test_loader_serves_bars_inside_listed_window(self, foo_store: SilverStore) -> None:
        bars = foo_store.bars("FOOUSDT", "1h", FOO_LISTED, FOO_DELISTED)
        assert len(bars) == 22  # 24 hours of 2025-03-01 minus the two removed bars
        assert all(FOO_LISTED <= b.open_time_ms and b.close_time_ms <= FOO_DELISTED for b in bars)
        assert bars[0].symbol == "FOOUSDT"

    def test_registry_check_precedes_data_lookup(self, tmp_path: Path, synthetic_registry: SymbolRegistry) -> None:
        store = SilverStore(tmp_path / "empty", registry=synthetic_registry)
        with pytest.raises(SymbolNotListedError):
            store.bars("FOOUSDT", "1h", 0, FOO_DELISTED)
        with pytest.raises(DataIntegrityError):
            store.bars("FOOUSDT", "1h", FOO_LISTED, FOO_DELISTED)

    def test_default_store_uses_committed_registry(self, tmp_path: Path) -> None:
        store = SilverStore(tmp_path)
        assert "BTCUSDT" in store.registry
        with pytest.raises(SymbolNotListedError):
            store.bars("BTCUSDT", "1h", 0, parse_utc("2020-02-01"))


class TestRiskRule:
    """Predicate the E-15 risk policy applies (plan H.3, last row)."""

    def test_risk_rejects_new_exposure_on_delisted_symbol(self, synthetic_registry: SymbolRegistry) -> None:
        foo = synthetic_registry.get("FOOUSDT")
        assert foo.permits_intent(FOO_DELISTED + 1, reduce_only=False) is False
        assert foo.permits_intent(FOO_DELISTED, reduce_only=False) is True
        assert foo.permits_intent(FOO_LISTED - 1, reduce_only=False) is False

    def test_reduce_only_allowed_on_delisted_symbol(self, synthetic_registry: SymbolRegistry) -> None:
        foo = synthetic_registry.get("FOOUSDT")
        assert foo.permits_intent(FOO_DELISTED + 1, reduce_only=True) is True
        assert foo.permits_intent(FOO_DELISTED + 10**9, reduce_only=True) is True
        assert foo.permits_intent(FOO_LISTED - 1, reduce_only=True) is False, "no market yet: nothing to reduce"

    def test_record_invariants(self) -> None:
        with pytest.raises(SymbolRegistryError):
            SymbolRecord("X", "e", 10, 5, Decimal(1), (), "s")
        with pytest.raises(SymbolRegistryError):
            SymbolRecord("X", "e", 10, None, Decimal(0), (), "s")
        assert pl.__version__  # polars is imported for the silver fixture above
