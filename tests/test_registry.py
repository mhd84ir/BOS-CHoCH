"""Trial registry (plan task E-18; matrix row "Trial counting"): logged before the run, counts, concurrency."""

from __future__ import annotations

import json
import threading
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from pathlib import Path

import pytest

from cts.backtest.harness import Backtest
from cts.backtest.splits import DEFAULT_HYPOTHESIS_PATH, DEFAULT_PREREGISTRATION_PATH, Splits
from cts.core.time import parse_utc
from cts.core.types import Bar, Position, Regime, StructureSignal
from cts.strategies.base import BaseStrategy
from cts.validation.hypothesis_doc import HypothesisDocumentError, extract_preregistered_yaml, load_preregistered
from cts.validation.registry import (
    DEFAULT_HISTORICAL_PATH,
    DEFAULT_REGISTERED_TRIALS_H1_PATH,
    RegistryError,
    TrialBudgetExceededError,
    TrialRecord,
    TrialRegistry,
    bootstrap_registry,
    load_historical_trials,
    registered_trial_files,
)
from tests.harness_helpers import make_spec, run_synthetic, synthetic_market
from tests.synthetic import random_walk_bars


def _record(trial_id: str, *, hypothesis_id: str = "H1", reads_validation: bool = True, **kw: object) -> TrialRecord:
    base: dict[str, object] = {
        "trial_id": trial_id,
        "created_utc": "2026-10-17T00:00:00Z",
        "hypothesis_id": hypothesis_id,
        "strategy": "bos_choch",
        "variant": "leg_following",
        "params_json": json.dumps({"left_bars": 3}),
        "config_hash": "c" * 64,
        "data_manifest_hash": "d" * 64,
        "git_sha": "abc",
        "split": "validation" if reads_validation else "train",
        "cost_multiplier": "1.0",
        "purpose": "research",
        "status": "running",
        "reads_validation": reads_validation,
    }
    base.update(kw)
    return TrialRecord(**base)  # type: ignore[arg-type]


class TestRecords:
    def test_register_complete_and_read_back(self, tmp_path: Path) -> None:
        with TrialRegistry(tmp_path / "t.db") as reg:
            stored = reg.register(_record("a"))
            assert stored.seq == 1 and stored.status == "running" and stored.metrics is None
            done = reg.complete("a", "completed", metrics={"bars": 10, "sharpe_naive": 1.5})
            assert done.status == "completed" and done.metrics == {"bars": 10, "sharpe_naive": 1.5}
            assert done.updated_utc is not None and reg.metric_values("H1", "sharpe_naive") == [1.5]
            assert reg.metric_values("H1", "missing") == []
            with pytest.raises(RegistryError):
                reg.complete("nope", "completed")
            with pytest.raises(RegistryError):
                reg.complete("a", "running")
            exported = reg.export()
            assert [e["trial_id"] for e in exported] == ["a"] and exported[0]["params"] == {"left_bars": 3}

    def test_duplicate_trial_id_is_refused(self, tmp_path: Path) -> None:
        with TrialRegistry(tmp_path / "t.db") as reg:
            reg.register(_record("a"))
            with pytest.raises(RegistryError, match="already registered"):
                reg.register(_record("a"))
            assert reg.count_all() == 1

    def test_record_validation(self) -> None:
        with pytest.raises(RegistryError):
            _record("a", status="done")
        with pytest.raises(RegistryError):
            _record("a", params_json="{not json")
        with pytest.raises(RegistryError):
            _record("")

    def test_closed_registry_refuses(self, tmp_path: Path) -> None:
        reg = TrialRegistry(tmp_path / "t.db")
        reg.close()
        with pytest.raises(RegistryError):
            reg.register(_record("a"))

    def test_rows_persist_across_connections_and_wal_mode(self, tmp_path: Path) -> None:
        path = tmp_path / "t.db"
        with TrialRegistry(path) as reg:
            reg.register(_record("a"))
            mode = reg._conn.execute("PRAGMA journal_mode").fetchone()[0]
            assert str(mode).lower() == "wal"
        with TrialRegistry(path) as again:
            assert again.get("a") is not None and again.count("H1") == 1


class TestCounting:
    def test_count_per_family_counts_validation_readers_only(self, tmp_path: Path) -> None:
        with TrialRegistry(tmp_path / "t.db") as reg:
            reg.register(_record("v1"))
            reg.register(_record("v2", purpose="cost_sensitivity"))
            reg.register(_record("v3", purpose="probe", status="completed"))
            reg.register(_record("t1", reads_validation=False))
            reg.register(_record("x1", hypothesis_id="H2"))
            reg.complete("v1", "failed", error="boom")  # a failed run still read the data: it counts
            assert reg.count("H1") == 3
            assert reg.count("H1", all_splits=True) == 4
            assert reg.count("H2") == 1 and reg.count("H3") == 0
            assert reg.count_all() == 4, "N for the DSR: validation-reading trials of every family (rule R1)"
            assert reg.count_all(all_splits=True) == 5
            assert [t.trial_id for t in reg.trials("H1", reads_validation=True)] == ["v1", "v2", "v3"]
            assert [t.trial_id for t in reg.trials(purpose="probe")] == ["v3"]
            assert [t.trial_id for t in reg.trials(status="failed")] == ["v1"]

    def test_ceiling_refuses_the_next_validation_trial(self, tmp_path: Path) -> None:
        with TrialRegistry(tmp_path / "t.db") as reg:
            reg.register(_record("a"), ceiling=2)
            reg.register(_record("b"), ceiling=2)
            with pytest.raises(TrialBudgetExceededError):
                reg.register(_record("c"), ceiling=2)
            assert reg.count("H1") == 2 and reg.get("c") is None
            reg.register(_record("train-only", reads_validation=False), ceiling=2)  # does not touch the count
            reg.register(_record("other-family", hypothesis_id="H2"), ceiling=2)
            assert reg.count("H1") == 2

    def test_two_concurrent_writers(self, tmp_path: Path) -> None:
        """Plan E-18 test: two writers registering at once; every row lands exactly once, no lock error."""
        path = tmp_path / "t.db"
        per_writer = 40
        barrier = threading.Barrier(2)

        def writer(tag: str) -> int:
            with TrialRegistry(path) as reg:
                barrier.wait(timeout=30)  # a worker that dies before the barrier must fail the test, not hang it
                for i in range(per_writer):
                    reg.register(_record(f"{tag}-{i}"), ceiling=1_000)
                    reg.complete(f"{tag}-{i}", "completed", metrics={"i": i})
                return reg.count("H1")

        with ThreadPoolExecutor(max_workers=2) as pool:
            counts = list(pool.map(writer, ["w1", "w2"]))
        assert max(counts) == 2 * per_writer
        with TrialRegistry(path) as reg:
            assert reg.count("H1") == 2 * per_writer
            ids = {t.trial_id for t in reg.trials("H1")}
            assert ids == {f"w{w}-{i}" for w in (1, 2) for i in range(per_writer)}
            assert all(t.status == "completed" for t in reg.trials("H1"))

    def test_concurrent_writers_cannot_both_pass_the_ceiling(self, tmp_path: Path) -> None:
        path = tmp_path / "t.db"
        barrier = threading.Barrier(2)
        ceiling = 25

        def writer(tag: str) -> int:
            accepted = 0
            with TrialRegistry(path) as reg:
                barrier.wait(timeout=30)  # a worker that dies before the barrier must fail the test, not hang it
                for i in range(30):
                    try:
                        reg.register(_record(f"{tag}-{i}"), ceiling=ceiling)
                        accepted += 1
                    except TrialBudgetExceededError:
                        pass
            return accepted

        with ThreadPoolExecutor(max_workers=2) as pool:
            accepted = sum(pool.map(writer, ["a", "b"]))
        assert accepted == ceiling
        with TrialRegistry(path) as reg:
            assert reg.count("H1") == ceiling


class TestPreregistrationAndHistory:
    def test_import_preregistration_is_idempotent_and_hash_checked(self, tmp_path: Path) -> None:
        with TrialRegistry(tmp_path / "t.db") as reg:
            rec = reg.import_preregistration(DEFAULT_PREREGISTRATION_PATH)
            assert rec.hypothesis_id == "H1" and len(rec.sha256) == 64 and rec.document == "docs/HYPOTHESIS.md"
            again = reg.import_preregistration(DEFAULT_PREREGISTRATION_PATH)
            assert again == rec and len(reg.preregistrations()) == 1
            # an edited hypothesis document cannot be registered
            edited = tmp_path / "HYPOTHESIS.md"
            edited.write_text(DEFAULT_HYPOTHESIS_PATH.read_text() + "\nedit\n")
            with pytest.raises(RegistryError, match="edited after registration"):
                reg.import_preregistration(DEFAULT_PREREGISTRATION_PATH, hypothesis_path=edited)
            # a different hash for the same family is refused
            other = tmp_path / "prereg.json"
            other.write_text(json.dumps({"hypothesis_family": "H1", "sha256": "0" * 64, "document": "x"}))
            with pytest.raises(RegistryError, match="different pre-registration hash"):
                reg.import_preregistration(other, hypothesis_path=None)
            bad = tmp_path / "bad.json"
            bad.write_text(json.dumps({"hypothesis_family": "H1"}))
            with pytest.raises(RegistryError):
                reg.import_preregistration(bad, hypothesis_path=None)

    def test_historical_probes_are_eight_validation_runs(self) -> None:
        records = load_historical_trials(DEFAULT_HISTORICAL_PATH)
        assert len(records) == 8
        assert all(r.purpose == "probe" and r.reads_validation and r.hypothesis_id == "H1" for r in records)
        assert all(r.status == "completed" and r.metrics is not None for r in records)
        created = [r.created_utc for r in records]
        assert created == sorted(created)
        assert created[0].startswith("2026-10-15") and created[-1].startswith("2026-10-16")
        windows = {(r.window_start_ms, r.window_end_ms) for r in records}
        assert (parse_utc("2024-02-01"), parse_utc("2025-05-31T23:59:59.999Z")) in windows, "the full-split probe"
        full = [r for r in records if r.window_end_ms == parse_utc("2025-05-31T23:59:59.999Z")]
        assert len(full) == 1 and full[0].variant == "bos_entry_choch_exit"
        assert full[0].metrics is not None and full[0].metrics["closed_trades"] == 26 and full[0].metrics["halted"]
        strategies = sorted({(r.strategy, r.variant) for r in records})
        assert strategies == [
            ("bos_choch", "bos_entry_choch_exit"),
            ("bos_choch", "leg_following"),
            ("buy_hold", "default"),
        ]
        splits = Splits.load()
        for r in records:
            assert r.window_start_ms is not None and r.window_end_ms is not None
            assert splits.overlapping(r.window_start_ms, r.window_end_ms) == ("validation",)
            assert float(str((r.metrics or {})["sharpe_naive"])) == float(str((r.metrics or {})["sharpe_naive"]))

    def test_historical_import_is_idempotent_and_refuses_conflicts(self, tmp_path: Path) -> None:
        records = load_historical_trials(DEFAULT_HISTORICAL_PATH)
        with TrialRegistry(tmp_path / "t.db") as reg:
            assert reg.import_historical(records) == 8
            assert reg.import_historical(records) == 0
            assert reg.count("H1") == 8
            changed = records[0]
            fields = {f: getattr(changed, f) for f in changed.__dataclass_fields__}
            tampered = TrialRecord(**{**fields, "git_sha": "zz"})
            with pytest.raises(RegistryError, match="different content"):
                reg.import_historical([tampered])

    def test_bootstrap_registry(self, tmp_path: Path) -> None:
        with bootstrap_registry(tmp_path / "t.db") as reg:
            assert reg.preregistration("H1") is not None and reg.count("H1") == 38 == reg.count_all()
            reg.register(_record("new"))
            assert reg.count("H1") == 39
        with bootstrap_registry(tmp_path / "t.db") as reg:
            assert reg.count("H1") == 39, "bootstrapping again adds nothing"
            out = reg.export_json(tmp_path / "export.json")
            payload = json.loads(out.read_text())
            assert len(payload["trials"]) == 39 and payload["preregistration"][0]["hypothesis_id"] == "H1"
        with bootstrap_registry(tmp_path / "probes-only.db", registered_trials_paths=[]) as reg:
            assert reg.count("H1") == 8, "without the restored campaign rows only the probes are imported"


class TestRestoredH1Trials:
    """Task E-36 (docs/decisions/bos_choch_closure.md §5): the 37 validation-reading H1 trials, back from the export,
    plus the one benchmark trial of the 2026-10-23 status audit (`config/registered_trials_h1_audit.json`)."""

    AUDIT = DEFAULT_REGISTERED_TRIALS_H1_PATH.with_name("registered_trials_h1_audit.json")

    EXPORT = Path(__file__).resolve().parent.parent / "docs" / "decisions" / "gate_c_evidence" / "registry_export.json"
    VALIDATION_WINDOW = {"start": "2024-02-01T00:00:00.000Z", "end": "2025-05-31T23:59:59.999Z"}

    def test_file_holds_the_37_exported_trials_with_their_hashes(self) -> None:
        assert registered_trial_files() == [DEFAULT_REGISTERED_TRIALS_H1_PATH, self.AUDIT]
        records = load_historical_trials(DEFAULT_REGISTERED_TRIALS_H1_PATH)
        export = json.loads(self.EXPORT.read_text(encoding="utf-8"))
        assert len(records) == 37 == len(export["trials"])
        assert all(r.hypothesis_id == "H1" and r.reads_validation and r.status == "completed" for r in records)
        by_id = {t["trial_id"]: t for t in export["trials"]}
        hash_fields = ("config_hash", "risk_config_hash", "execution_config_hash", "data_manifest_hash", "git_sha")
        for r in records:
            exported = by_id[r.trial_id]
            assert all(getattr(r, f) == exported[f] for f in hash_fields), r.trial_id
            assert r.metrics_json == exported["metrics_json"] and r.notes_json == exported["notes_json"]
            assert r.params_json == exported["params_json"] and r.created_utc == exported["created_utc"]
            assert r.metrics is not None and "sharpe_naive" in r.metrics, "the E-19 statistics are kept"
        purposes = {p: sum(1 for r in records if r.purpose == p) for p in {r.purpose for r in records}}
        assert purposes == {"probe": 8, "sanity": 1, "research": 2, "baseline": 5, "cost_sensitivity": 21}
        full = [r for r in records if r.notes.get("window_utc") == self.VALIDATION_WINDOW]
        assert len(full) == 30, "30 trials span the whole validation split (rule R2 reads the window from the notes)"
        assert {r.strategy for r in records} == {"bos_choch", "buy_hold", "flat", "tsm_12_1", "donchian_20_55"}
        splits = Splits.load()
        for r in records:
            assert r.window_start_ms is not None and r.window_end_ms is not None
            assert splits.overlapping(r.window_start_ms, r.window_end_ms) == ("validation",)

    def test_probes_are_a_subset_and_the_import_is_idempotent(self, tmp_path: Path) -> None:
        probes = load_historical_trials(DEFAULT_HISTORICAL_PATH)
        restored = {r.trial_id: r for r in load_historical_trials(DEFAULT_REGISTERED_TRIALS_H1_PATH)}
        assert {p.trial_id for p in probes} <= set(restored)
        assert all(restored[p.trial_id] == p for p in probes), "identical rows: the double import cannot conflict"
        with TrialRegistry(tmp_path / "t.db") as reg:
            assert reg.import_historical(probes) == 8
            assert reg.import_historical(restored.values()) == 29
            assert reg.import_historical(restored.values()) == 0 and reg.count("H1") == 37 == reg.count_all()
            assert reg.count("H1", all_splits=True) == 37 and reg.trials("H1", reads_validation=False) == []
            sharpes = reg.metric_values("H1", "sharpe_naive")
            assert len(sharpes) == 37 and all(abs(s) < 10 for s in sharpes)

    def test_audit_file_holds_the_38th_trial_the_unhalted_benchmark(self) -> None:
        """status_audit_2026-10-23.md item 2: buy-and-hold on the validation split without the envelope."""
        records = load_historical_trials(self.AUDIT)
        assert len(records) == 1
        r = records[0]
        assert r.trial_id == "audit-buy_hold-validation-nohalt" and r.hypothesis_id == "H1" and r.reads_validation
        assert r.strategy == "buy_hold" and r.purpose == "benchmark_no_halt" and r.status == "completed"
        phase1 = {x.risk_config_hash for x in load_historical_trials(DEFAULT_REGISTERED_TRIALS_H1_PATH)}
        assert r.risk_config_hash not in phase1, "the envelope was changed (halt and daily-loss limit disabled)"
        assert r.window_start_ms is not None and r.window_end_ms is not None
        assert Splits.load().overlapping(r.window_start_ms, r.window_end_ms) == ("validation",)
        assert r.metrics is not None and r.metrics["halted"] is False and float(r.metrics["net_return"]) > 0.6

    def test_fresh_bootstrap_counts_38_and_refuses_a_tampered_record(self, tmp_path: Path) -> None:
        with bootstrap_registry(tmp_path / "t.db") as reg:
            assert reg.count_all() == 38 and reg.count("H1") == 38 and reg.count("H2") == 0
            assert [t.trial_id for t in reg.trials("H1")][:3] == [
                "historical-probe-buy-hold",
                "historical-probe-leg_following",
                "historical-probe-bos_entry_choch_exit",
            ]
        payload = json.loads(DEFAULT_REGISTERED_TRIALS_H1_PATH.read_text(encoding="utf-8"))
        payload["trials"][10]["git_sha"] = "tampered"
        tampered = tmp_path / "registered_trials_h1.json"
        tampered.write_text(json.dumps(payload))
        with pytest.raises(RegistryError, match="different content"):
            bootstrap_registry(tmp_path / "t.db", registered_trials_paths=[tampered])


class TestHypothesisDocument:
    def test_section_8_1_parses_to_the_frozen_quantities(self) -> None:
        pre = load_preregistered(DEFAULT_HYPOTHESIS_PATH)
        assert pre.hypothesis_family == "H1" and pre.trial_ceiling == 150 and pre.planned_total == 68
        assert pre.cost_multipliers == (0.5, 1.0, 2.0, 3.0) and pre.annualization_periods == 8760
        assert pre.unit_notional_usd == 1000 and pre.initial_equity_usd == 2000
        assert len(pre.grid_points()) == 27 and (3, 3, 5) in pre.grid_points()
        assert pre.primary_params == {"left_bars": 3, "right_bars": 3, "min_bars": 5, "max_swings": 200}
        assert pre.thresholds["min_closed_trades"] == 100 and pre.kill_levels["e6_plateau_score_min"] == 0.6
        assert pre.decision_split == "validation" and pre.alternative_timeframes == ("4h", "15m")

    def test_missing_block_raises(self) -> None:
        with pytest.raises(HypothesisDocumentError):
            extract_preregistered_yaml("# no section\n")
        with pytest.raises(HypothesisDocumentError):
            extract_preregistered_yaml("### 8.1 Machine-readable copy\n\nno fence\n")


# --------------------------------------------------------------------------------------
# the harness registers before the first bar and counts validation windows
# --------------------------------------------------------------------------------------


class RegistryProbe(BaseStrategy):
    """Looks the trial up in the registry on the first bar: the row must already exist as ``running``."""

    strategy = "flat"
    variants = ("default",)

    def __init__(self, registry: TrialRegistry, trial_id: str) -> None:
        super().__init__("default", "BTCUSDT")
        self._registry = registry
        self._trial_id = trial_id
        self.seen_status: str | None = None

    def _target(self, bar: Bar, structure: StructureSignal | None, regime: Regime, position: Position) -> str:
        if self.seen_status is None:
            row = self._registry.get(self._trial_id)
            self.seen_status = "absent" if row is None else row.status
        return "flat"


def test_harness_registers_the_trial_before_the_first_bar(tmp_path: Path) -> None:
    bars = random_walk_bars(30, seed=2, volume=Decimal("5000"))
    with TrialRegistry(tmp_path / "t.db") as reg:
        probe = RegistryProbe(reg, "probe-run")
        spec = make_spec(bars, strategy="flat", variant="default", trial_id="probe-run")
        bt = Backtest(spec, synthetic_market(bars), artifacts_dir=tmp_path, strategy=probe, registry=reg)
        bt.run()
        assert probe.seen_status == "running"
        row = reg.get("probe-run")
        assert row is not None and row.status == "completed" and row.metrics is not None
        assert row.metrics["bars"] == 30 and row.purpose == "test" and row.cost_multiplier == "1"
        assert row.reads_validation is False and row.split == "synthetic"
        assert json.loads(row.notes_json)["strategy_id"] == "flat/default"


def test_harness_counts_a_validation_window_and_enforces_the_ceiling(tmp_path: Path) -> None:
    bars = random_walk_bars(30, seed=2, start_ms=parse_utc("2024-06-01"), volume=Decimal("5000"))
    with TrialRegistry(tmp_path / "t.db") as reg:
        run_synthetic(tmp_path, bars, registry=reg, strategy="flat", variant="default", trial_id="val-1")
        assert reg.count("H1") == 1 and reg.get("val-1") is not None
        # fill the family up to the pre-registered ceiling (150) with historical rows: the next run is refused
        for i in range(149):
            reg.register(_record(f"filler-{i}", purpose="probe", status="completed"))
        assert reg.count("H1") == 150
        with pytest.raises(TrialBudgetExceededError):
            run_synthetic(tmp_path / "b", bars, registry=reg, strategy="flat", variant="default", trial_id="val-2")
        assert reg.get("val-2") is None and reg.count("H1") == 150
        # a train-split window is not counted and still runs
        train = random_walk_bars(30, seed=2, volume=Decimal("5000"))
        run_synthetic(tmp_path / "c", train, registry=reg, strategy="flat", variant="default", trial_id="train-1")
        assert reg.count("H1") == 150 and reg.count("H1", all_splits=True) == 151
