"""The CLI on a symbol set (E-43): an offline two-symbol store built from the committed Vision ZIPs.

Moved at E-60 (2026-11-09): the store holds one month, March 2025, which lies inside the validation split, and the CLI's
default family H1 is decided, so it registers no validation read any more. The runs whose subject is the CLI's
plumbing (the set harness, the symbols file, the single-symbol path) are made under the undecided test family ``HX``
(``tests/decided_helpers.py``); what the decided families answer on the same window is pinned in the last test.

Moved at E-61 (2026-11-09): a trial that reads the validation split is registered only under a frozen governing
document, and the CLI takes the document from the id, so the bare ``HX``, which has none, is refused as well. Every
test of this module runs with the family map resolving ``HX`` to the test family's frozen document (``hx_governed``,
``tests/conftest.py``); what an id with no document answers is pinned in the last test.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

import scripts.backfill as backfill
from cts.backtest import __main__ as cli
from cts.backtest.portfolio import SET_RESULT_FILES
from cts.backtest.result import read_jsonl
from cts.data.binance_vision import Dataset, LocalFetcher, sha256_hex
from cts.validation.registry import TrialRegistry
from tests.decided_helpers import UNDECIDED_ID

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "vision"
SYMBOLS = ("BTCUSDT", "ETHUSDT")
#: E-61: the March 2025 runs under ``HX`` are governed by the test family's frozen document
pytestmark = pytest.mark.usefixtures("hx_governed")


def _mirror(tmp_path: Path) -> Path:
    """The 2025-03 BTCUSDT samples (klines with the planted anomalies, mark klines, funding) under both symbols."""
    mirror = tmp_path / "mirror"
    (mirror / "markPriceKlines").mkdir(parents=True)
    for symbol in SYMBOLS:
        for name in ("BTCUSDT-1h-2025-03.zip", "BTCUSDT-fundingRate-2025-03.zip"):
            new = name.replace("BTCUSDT", symbol)
            shutil.copy(FIXTURES / name, mirror / new)
            (mirror / f"{new}.CHECKSUM").write_text(f"{sha256_hex((FIXTURES / name).read_bytes())}  {new}\n")
        mark = "BTCUSDT-1h-2025-03.zip"
        new = mark.replace("BTCUSDT", symbol)
        shutil.copy(FIXTURES / "markPriceKlines" / mark, mirror / "markPriceKlines" / new)
        digest = sha256_hex((FIXTURES / "markPriceKlines" / mark).read_bytes())
        (mirror / "markPriceKlines" / f"{new}.CHECKSUM").write_text(f"{digest}  {new}\n")
    return mirror


@pytest.fixture(scope="module")
def offline_set(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("set")
    backfill.run_backfill_many(
        symbols=list(SYMBOLS),
        months=["2025-03"],
        datasets=[(Dataset.KLINES, "1h"), (Dataset.MARK_PRICE_KLINES, "1h"), (Dataset.FUNDING_RATE, None)],
        data_dir=root / "data",
        state_dir=root / "state",
        today="2026-10-15",
        fetch=LocalFetcher(_mirror(root)),
        report_path=root / "set.json",
        report_dir=root / "reports",
        universe=None,
        workers=2,
        log=lambda _msg: None,
    )
    return root / "data"


def _args(data_dir: Path, artifacts: Path, hypothesis_id: str = UNDECIDED_ID) -> list[str]:
    """One month of (validation) data against a throwaway registry next to the artifacts (never state/trials.db),
    under the undecided test family unless a test names another id."""
    return [
        "--hypothesis-id",
        hypothesis_id,
        "--start",
        "2025-03-01",
        "--end",
        "2025-03-31T23:59:59.999Z",
        "--warmup-bars",
        "0",
        "--data-dir",
        str(data_dir),
        "--artifacts-dir",
        str(artifacts),
        "--registry",
        str(artifacts / "trials.db"),
        "--quiet",
    ]


def test_two_symbols_run_the_set_harness(offline_set: Path, tmp_path: Path) -> None:
    rc = cli.main(
        [
            "--strategy",
            "buy_hold",
            "--symbol",
            "ETHUSDT",
            "--symbol",
            "BTCUSDT",
            "--trial-id",
            "set-cli",
            *_args(offline_set, tmp_path),
        ]
    )
    assert rc == 0
    out = tmp_path / "runs" / "set-cli"
    for name in SET_RESULT_FILES:
        assert (out / name).is_file(), name
    metrics = json.loads((out / "metrics.json").read_text())
    assert metrics["run_kind"] == "symbol_set" and metrics["symbols"] == ["BTCUSDT", "ETHUSDT"]
    assert metrics["closes"] == 742 and metrics["symbol_bars"] == 2 * 742 and metrics["status"] == "completed"
    assert metrics["per_symbol"]["BTCUSDT"]["fills"] >= 1 and metrics["per_symbol"]["ETHUSDT"]["fills"] >= 1
    assert metrics["forced_closes"] == 0 and metrics["mark_missing"] == 0
    trial = json.loads((out / "trial.json").read_text())
    assert trial["symbol"] == "BTCUSDT+ETHUSDT" and trial["split"] == "validation" and trial["reads_validation"] is True
    assert trial["notes"]["run_kind"] == "symbol_set" and len(trial["data_manifest_hash"]) == 64
    assert (
        trial["notes"]["per_symbol_data_manifest_hash"]["BTCUSDT"]
        != trial["notes"]["per_symbol_data_manifest_hash"]["ETHUSDT"]
    ), "the same bytes under two symbols still hash differently per symbol (the set hash is keyed by symbol)"
    fills = read_jsonl(out / "fills.jsonl")
    assert {f["symbol"] for f in fills} == set(SYMBOLS)
    with TrialRegistry(tmp_path / "trials.db") as registry:
        row = registry.get("set-cli")
        # 39 restored H1 rows (the audit's benchmark and probe-h1-val of 2026-10-24 included); this run is HX's
        assert row is not None and row.notes["symbol_count"] == 2 and row.hypothesis_id == UNDECIDED_ID
        assert registry.count("H1") == 39 and registry.count(UNDECIDED_ID) == 1 and registry.count_all() == 88 + 1


def test_symbols_file_and_a_derived_registry_row(offline_set: Path, tmp_path: Path) -> None:
    listing = tmp_path / "symbols.txt"
    listing.write_text("BTCUSDT\nETHUSDT\n", encoding="utf-8")
    rc = cli.main(
        ["--strategy", "flat", "--symbols-file", str(listing), "--trial-id", "set-file", *_args(offline_set, tmp_path)]
    )
    assert rc == 0
    metrics = json.loads((tmp_path / "runs" / "set-file" / "metrics.json").read_text())
    assert metrics["symbol_count"] == 2 and metrics["fills"] == 0 and metrics["decisions"] == 0
    # a symbol absent from the committed registry and the universe file is refused (exit code 2), not guessed
    rc = cli.main(
        [
            "--strategy",
            "flat",
            "--symbol",
            "BTCUSDT",
            "--symbol",
            "NOPEUSDT",
            "--trial-id",
            "nope",
            *_args(offline_set, tmp_path),
        ]
    )
    assert rc == 2


def test_single_symbol_path_is_unchanged(offline_set: Path, tmp_path: Path) -> None:
    rc = cli.main(
        ["--strategy", "buy_hold", "--symbol", "ETHUSDT", "--trial-id", "single-eth", *_args(offline_set, tmp_path)]
    )
    assert rc == 0
    metrics = json.loads((tmp_path / "runs" / "single-eth" / "metrics.json").read_text())
    assert "run_kind" not in metrics and metrics["bars"] == 742
    trial = json.loads((tmp_path / "runs" / "single-eth" / "trial.json").read_text())
    assert trial["symbol"] == "ETHUSDT" and "run_kind" not in trial["notes"]


def test_a_withdrawn_family_is_refused_and_so_is_a_validation_trial_under_the_decided_h3(
    offline_set: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """E-47 / E-48 / E-60: H2 (withdrawn) registers nothing (exit code 3). H3 and H3-dev are governed by the document
    frozen on 2026-10-28, which admitted a validation-reading trial until the family's decision was made binding.

    Moved at E-60 (it was ``…_and_the_frozen_h3_admits_a_validation_trial``): H3 is decided FAIL
    (``docs/decisions/gate_c_h3.md``), so the same two runs are refused with exit code 3 before a row is registered,
    and the admission a frozen document gives is exercised under the undecided test family. The test split stays
    locked.

    Moved at E-61: that admission is a frozen document's and no longer an absent one's. ``HX`` runs here under its
    frozen copy (the module's ``hx_governed``); an id of no family and no document, ``HY``, is refused the same
    window with exit code 3 before a row is registered."""

    def run(hid: str, *extra: str) -> int:
        return cli.main(
            [
                "--strategy",
                "flat",
                "--symbol",
                "BTCUSDT",
                "--symbol",
                "ETHUSDT",
                "--trial-id",
                f"{hid}-set",
                *_args(offline_set, tmp_path, hid),
                *extra,
            ]
        )

    assert run("H2") == 3 and "WITHDRAWN" in capsys.readouterr().err
    assert not (tmp_path / "runs" / "H2-set").exists()
    for hid in ("H3", "H3-dev"):
        assert run(hid) == 3, hid
        err = capsys.readouterr().err
        assert err.startswith(f"refused: trial '{hid}-set' under family {hid!r} is refused: family H3 is decided FAIL")
        assert "docs/decisions/gate_c_h3.md" in err and "train-only trials remain allowed" in err
        assert not (tmp_path / "runs" / f"{hid}-set").exists()
    assert run("HY") == 3
    err = capsys.readouterr().err
    assert err.startswith("refused: trial 'HY-set' under family 'HY' reads the validation split but its governing")
    assert "docs/HYPOTHESIS_HY.md does not exist" in err and "a new family needs its own document, frozen" in err
    assert not (tmp_path / "runs" / "HY-set").exists()
    assert run(UNDECIDED_ID) == 0
    trial = json.loads((tmp_path / "runs" / f"{UNDECIDED_ID}-set" / "trial.json").read_text())
    assert trial["hypothesis_id"] == UNDECIDED_ID and trial["reads_validation"] is True
    assert trial["split"] == "validation"
    with TrialRegistry(tmp_path / "trials.db") as registry:
        assert registry.count("H2", all_splits=True) == 0 and registry.count("HY", all_splits=True) == 0
        # errata E4 (2026-10-30): the bootstrap restores the failed first decision-window trial h3-h3a-1x under H3;
        # Gate C of H3 (2026-11-03): and the 47 trials of the decision-window campaign (46 completed, 1 failed)
        assert registry.count("H3") == 48 and registry.count("H3", all_splits=True) == 48, "the refused run added none"
        # E-48: 39 = probe-h1-val (the orchestrator's one-day validation probe of 2026-10-24) is the 39th H1 row;
        # the 35 restored H3-dev rows are the imported development history plus probe-h3dev-train, all train-only
        assert registry.count("H3-dev", all_splits=True) == 35 and registry.count("H3-dev") == 0
        # Gate C of H4 (2026-11-04): the bootstrap restores H4's one decision-window trial h4-h4a-1x as well
        assert registry.count("H4") == 1 and registry.count_all() == 88 + 1, "rule R1 counts this test's one HX run"
    # the test split stays locked whatever the family's status (exit code 3 before any data is read)
    common = ["--data-dir", str(offline_set), "--artifacts-dir", str(tmp_path), "--registry", str(tmp_path / "t.db")]
    rc = cli.main(["--strategy", "flat", "--split", "test", "--hypothesis-id", "H3", *common])
    assert rc == 3 and "locked" in capsys.readouterr().err
    with TrialRegistry(tmp_path / "t.db") as registry:  # bootstrapped before the refusal; nothing registered by it
        assert registry.count_all() == 88 and registry.trials(status="running") == []
