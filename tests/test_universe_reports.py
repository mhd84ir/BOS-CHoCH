"""Quality-report aggregation and funding-interval facts over a symbol set (E-42 items 3 and 5; offline)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import scripts.aggregate_quality_report as aggregate
import scripts.backfill as backfill
import scripts.funding_intervals as intervals
from cts.data.binance_vision import Dataset, LocalFetcher
from tests.test_backfill_sets import _mirror

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "vision"


@pytest.fixture(scope="module")
def set_run(tmp_path_factory: pytest.TempPathFactory) -> Path:
    tmp = tmp_path_factory.mktemp("reports")
    mirror = _mirror(tmp, ["BTCUSDT", "ETHUSDT"])
    backfill.run_backfill_many(
        symbols=["BTCUSDT", "ETHUSDT"],
        months=["2020-02", "2025-03", "2026-09"],
        datasets=[(Dataset.KLINES, "1h"), (Dataset.MARK_PRICE_KLINES, "1h"), (Dataset.FUNDING_RATE, None)],
        data_dir=tmp / "data",
        state_dir=tmp / "state",
        today="2026-10-15",
        fetch=LocalFetcher(mirror),
        report_path=tmp / "set.json",
        report_dir=tmp / "reports",
        workers=2,
        log=lambda _msg: None,
    )
    # the real 2026-09 funding sample (with the injected 4 h settlement) under BTCUSDT only
    backfill.run_backfill(
        symbol="BTCUSDT",
        months=["2026-09"],
        datasets=[(Dataset.FUNDING_RATE, None)],
        data_dir=tmp / "data",
        state_dir=tmp / "state",
        today="2026-10-15",
        fetch=LocalFetcher(FIXTURES),
        log=lambda _msg: None,
    )
    (tmp / "symbols.txt").write_text("BTCUSDT\nETHUSDT\nNODATAUSDT\n")
    return tmp


class TestAggregate:
    def test_document(self, set_run: Path) -> None:
        out = set_run / "quality.json"
        rc = aggregate.main(
            [
                "--report-dir",
                str(set_run / "reports"),
                "--set-report",
                str(set_run / "set.json"),
                "--symbols-file",
                str(set_run / "symbols.txt"),
                "--data-dir",
                str(set_run / "data"),
                "--out",
                str(out),
            ]
        )
        assert rc == 0
        doc = json.loads(out.read_text())
        assert doc["symbols_without_report"] == ["NODATAUSDT"] and doc["totals"]["symbols"] == 2
        assert len(doc["data_set_manifest_hash"]) == 64 and doc["source"]["today"] == "2026-10-15"
        btc = doc["per_symbol"]["BTCUSDT"]["datasets"]
        k = btc["klines:1h"]
        assert k["months_with_data"] == 2 and k["months_missing"] == ["2026-09"] and k["files_failed"] == []
        # two gap_before bars: the first bar of 2025-03 (years after 2020-02 in this sparse fixture), the injected gap
        assert k["rows"] == 772 and k["expected_bars"] == 696 + 744 and k["flags"]["gap_before"] == 2
        assert k["flags"]["duplicate"] == 1 and k["flags"]["zero_volume"] == 1 and k["flags"]["flash_wick"] >= 1
        assert k["first_utc"] == "2020-02-01T00:00:00.000Z" and k["last_utc"] == "2025-03-31T23:59:59.999Z"
        assert k["months_with_gaps"] == 1 and k["missing_bars_inside_months"] >= 2 and k["silver_bytes"] > 0
        assert k["months_flagged_over_1pct"] == []
        f = btc["fundingRate"]
        assert f["rows"] == 93 and f["flags"] == {"invalid_rate": 0, "duplicate": 0, "interval_anomaly": 0}
        assert f["first_utc"].startswith("2025-03-01T00:00:00") and "expected_bars" not in f
        assert doc["symbols_mark_starts_after_klines"] == {} and doc["symbols_with_gaps"]["ETHUSDT"]["gap_bars"] == 2
        assert doc["symbols_with_missing_months"]["BTCUSDT"]["klines:1h"] == ["2026-09"]
        assert doc["most_flagged_klines"][0]["symbol"] in {"BTCUSDT", "ETHUSDT"}
        assert doc["totals"]["klines_rows"] == 2 * 772 and doc["sizes"]["silver_bytes"] > 0

    def test_mark_later_detection(self, set_run: Path, tmp_path: Path) -> None:
        # a report set where the mark klines start a month after the klines
        reports = tmp_path / "reports"
        reports.mkdir()
        src = json.loads((set_run / "reports" / "BTCUSDT.json").read_text())
        (reports / "BTCUSDT.json").write_text(json.dumps(src))
        data = set_run / "data"
        doc = aggregate.aggregate(reports, ["BTCUSDT"], data, None)
        assert doc["symbols_mark_starts_after_klines"] == {}
        # drop the 2020-02 mark month from silver → mark starts 2025-03, after the klines' 2020-02
        import shutil

        shutil.copytree(data, tmp_path / "data2")
        shutil.rmtree(
            tmp_path / "data2" / "silver" / "binance" / "futures_um" / "BTCUSDT" / "markPriceKlines" / "1h" / "2020-02"
        )
        doc = aggregate.aggregate(reports, ["BTCUSDT"], tmp_path / "data2", None)
        assert doc["symbols_mark_starts_after_klines"]["BTCUSDT"]["mark_first_utc"].startswith("2025-03-01")


class TestFundingIntervals:
    def test_runs_and_changes(self, set_run: Path) -> None:
        facts = intervals.symbol_intervals(set_run / "data", "BTCUSDT", min_run=3)
        assert facts is not None
        assert facts["settlements"] == 93 + 13 and facts["declared_values"] == [8] and facts["declared_null"] == 0
        assert facts["declared_changes"] == [] and facts["first_utc"].startswith("2025-03-01")
        assert 8.0 in facts["observed_spacing_hours"]
        assert facts["observed_runs_shorter_than_min_run"] >= 1, "the injected 4 h settlement is a short run"
        assert facts["declared_vs_observed_disagree"] is True, "the 4 h settlement disagrees with the declared 8 h"
        assert intervals.symbol_intervals(set_run / "data", "NODATAUSDT") is None

    def test_cli_and_table(self, set_run: Path, tmp_path: Path) -> None:
        out, md = tmp_path / "fi.json", tmp_path / "fi.md"
        rc = intervals.main(
            [
                "--symbols-file",
                str(set_run / "symbols.txt"),
                "--data-dir",
                str(set_run / "data"),
                "--out",
                str(out),
                "--markdown",
                str(md),
            ]
        )
        assert rc == 0
        doc = json.loads(out.read_text())
        assert doc["symbols"] == 2 and doc["symbols_without_funding_data"] == ["NODATAUSDT"]
        assert doc["declared_values_histogram"] == {"8": 2} and doc["symbols_declared_vs_observed_disagree"] == [
            "BTCUSDT"
        ]
        assert md.read_text().startswith("| symbol |")
        table = intervals.markdown_table({"XUSDT": doc["per_symbol"]["BTCUSDT"]})
        assert "| XUSDT | 106 |" in table
