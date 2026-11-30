"""E-78: ``docs/HYPOTHESIS_H7.md``, family H7's pre-registration as a DRAFT (``h7_proposal.md`` §5.1 item 3).

* **A draft, and nothing else.** The parser reads its §8.1 block as family H7's, not frozen; no record, no
  configuration file named for H7 and no freeze sheet exists; the ceiling of 20 binds from the first validation read.
* **A draft admits nothing past the train split.** The family guard refuses a validation read under ``H7`` and
  ``H7-dev``, the test split stays locked to it, and its declared forward window governs no trial: every forward read
  keeps E-72's refusal word for word, in the guard and in the harness before a row is registered. Train-only work under
  ``H7-dev`` (the development grid) is admitted.
* **Every value is sourced.** The block's primary parameters are the committed YAML's, its envelope
  ``config/risk/h3.yaml`` and its costs ``config/execution/h3_research.yaml``; its thresholds and kill levels are H4's,
  the T6 names apart; its grid is ``H7_DEV_SPEC``'s; its count is the proposal's (88 + 11 = 99, ceiling 20, 108); its
  readings' windows are the calendar's; T2's ``V`` is recomputed from the committed rows with the evidence script's own
  functions.
* **The prose.** The owner's words as the proposal's blocks quote them, the forward-data rule of the proposal's §3.2,
  the figures quoted from the evidence, and the open questions, each marked ``pending_owner`` in the block.

No data, no ``CTS_DATA_DIR``, no network; the bars of the harness case are random walks dated after 2026-10-15.
"""

from __future__ import annotations

import importlib.util
import math
import re
from collections.abc import Mapping
from pathlib import Path
from types import ModuleType

import pytest
import yaml

from cts.backtest.harness import Backtest
from cts.backtest.splits import (
    STATUS_DRAFT,
    ForwardDataError,
    ForwardTrial,
    LockedTestSplitError,
    Splits,
    UnfrozenPreregistrationError,
    check_test_unlock,
    declared_family,
    document_status,
    governing_forward_window,
    guard_family_may_register,
    read_test_split_opening,
    require_before_forward,
)
from cts.core.time import MS_PER_DAY, parse_utc
from cts.research.campaign_h7 import H7_DEV_SPEC
from cts.strategies.catalog import load_strategy
from cts.validation.families import governing_paths, hypothesis_document_for
from cts.validation.gate import load_thresholds
from cts.validation.hypothesis_doc import (
    ForwardWindow,
    extract_preregistered_yaml,
    load_preregistered,
    preregistration_refusal,
    trial_ceiling_for,
)
from cts.validation.registry import TrialRegistry
from tests.harness_helpers import synthetic_market
from tests.test_forward_window_declaration import e72, forward_bars, forward_spec

ROOT = Path(__file__).resolve().parents[1]
H7_DOC = ROOT / "docs" / "HYPOTHESIS_H7.md"
H4_DOC = ROOT / "docs" / "HYPOTHESIS_H4.md"
PROPOSAL = ROOT / "docs" / "decisions" / "h7_proposal.md"
EVIDENCE_DIR = ROOT / "docs" / "decisions" / "h7_proposal_evidence"
EVIDENCE = EVIDENCE_DIR / "power_forward_h7.txt"
FORWARD_START = parse_utc("2027-02-01T00:00:00.000Z")
FORWARD_END = parse_utc("2030-01-31T23:59:59.999Z")
BOUNDARY = Splits.load().test.end_ms


def _flat(text: str) -> str:
    return " ".join(text.split())


def _raw() -> dict[str, object]:
    return dict(extract_preregistered_yaml(H7_DOC.read_text(encoding="utf-8")))


def _h7() -> dict[str, object]:
    block = _raw()["h7"]
    assert isinstance(block, dict)
    return block


def _section(number: str) -> str:
    text = H7_DOC.read_text(encoding="utf-8")
    start = text.index(f"\n## {number}. ")
    end = text.find("\n## ", start + 1)
    return _flat(text[start : end if end != -1 else len(text)])


def _evidence_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("power_forward_h7", EVIDENCE_DIR / "power_forward_h7.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestADraft:
    def test_the_family_map_resolves_h7_to_this_draft(self) -> None:
        assert hypothesis_document_for("H7") == hypothesis_document_for("H7-dev") == H7_DOC
        assert document_status(H7_DOC) == STATUS_DRAFT and declared_family(H7_DOC) == "H7"
        pre = load_preregistered(H7_DOC)
        assert pre.hypothesis_family == "H7" and pre.registered_utc == "DRAFT" and not pre.is_frozen
        assert (
            preregistration_refusal(H7_DOC, "H7") == "8.1 block: 'registered_utc' is 'DRAFT' to the parser, a draft's"
        )
        assert (
            H7_DOC.read_text(encoding="utf-8")
            .splitlines()[2]
            .startswith("**Status: DRAFT (E-78, 2026-11-30); not frozen.**")
        )

    def test_no_record_no_configuration_named_for_h7_and_no_freeze_sheet(self) -> None:
        assert not governing_paths("H7").record.exists()
        assert governing_paths("H7").record == ROOT / "config" / "preregistration_h7.json"
        assert not list((ROOT / "config").rglob("*h7*"))
        assert not list((ROOT / "docs" / "decisions").glob("h7_freeze*"))
        assert [p.name for p in (ROOT / "docs").glob("HYPOTHESIS_H7*")] == ["HYPOTHESIS_H7.md"]

    def test_its_ceiling_binds_from_the_first_validation_read(self) -> None:
        assert trial_ceiling_for("H7") == trial_ceiling_for("H7-dev") == 20

    def test_its_forward_window_is_declared_and_parses_as_a_drafts(self) -> None:
        pre = load_preregistered(H7_DOC)
        assert pre.forward_window == ForwardWindow(FORWARD_START, FORWARD_END)
        assert pre.forward_window.start_ms > BOUNDARY
        assert _raw()["decision_window"] == {
            "start": "2027-02-01T00:00:00.000Z",
            "end": "2030-01-31T23:59:59.999Z",
            "hours": 26304,
            "days": 1096,
        }
        assert (FORWARD_END + 1 - FORWARD_START) // MS_PER_DAY == 1096


class TestADraftAdmitsNothingPastTheTrainSplit:
    def test_no_validation_read_under_h7_or_h7_dev(self) -> None:
        for hypothesis_id in ("H7", "H7-dev"):
            with pytest.raises(UnfrozenPreregistrationError, match="is a DRAFT"):
                guard_family_may_register(hypothesis_id, H7_DOC, reads_validation=True)
            guard_family_may_register(hypothesis_id, H7_DOC, reads_validation=False)  # train-only: the grid

    def test_the_test_split_stays_locked_to_it(self) -> None:
        with pytest.raises((LockedTestSplitError, UnfrozenPreregistrationError)):
            check_test_unlock(
                True,
                H7_DOC,
                record_path=governing_paths("H7").record,
                write_marker=False,
                hypothesis_id="H7",
            )
        assert read_test_split_opening() is None

    @pytest.mark.parametrize("hypothesis_id", ["H7", "H7-dev"])
    @pytest.mark.parametrize(
        ("start", "end"),
        [
            ("2027-02-01T00:00:00.000Z", "2028-01-31T23:59:59.999Z"),  # R12
            ("2027-02-01T00:00:00.000Z", "2030-01-31T23:59:59.999Z"),  # R36, the whole declared window
        ],
    )
    def test_its_forward_window_governs_no_trial(self, hypothesis_id: str, start: str, end: str) -> None:
        trial = ForwardTrial(hypothesis_id, H7_DOC, parse_utc(start), parse_utc(end))
        assert governing_forward_window(trial) is None
        with pytest.raises(ForwardDataError) as caught:
            require_before_forward(BOUNDARY + 1, trial.end_ms, trial=trial, trial_id="r")
        assert str(caught.value) == e72("window", BOUNDARY + 1, trial.end_ms, "r")

    def test_a_forward_run_under_h7_is_refused_before_a_row_is_registered(self, tmp_path: Path) -> None:
        bars = forward_bars()
        with TrialRegistry(tmp_path / "trials.db") as registry:
            spec = forward_spec(bars, "fwd-h7", hypothesis_id="H7")
            bt = Backtest(
                spec, synthetic_market(bars), artifacts_dir=tmp_path / "art", registry=registry, hypothesis_path=H7_DOC
            )
            with pytest.raises(ForwardDataError) as caught:
                bt.run()
            assert str(caught.value) == e72("window", spec.start_ms, spec.end_ms, "fwd-h7")
            assert registry.count_all(all_splits=True) == 0
        assert not (tmp_path / "art").exists()


class TestTheBlockIsSourced:
    def test_primary_params_are_the_committed_yaml(self) -> None:
        params = load_strategy("lowvol_beta_balanced", "default").params

        def block(name: str) -> Mapping[str, object]:
            value = params[name]
            assert isinstance(value, Mapping), name
            return value

        sizing = block("sizing")
        vol_target = sizing["vol_target"]
        assert isinstance(vol_target, Mapping)
        flat = {
            "decision_hour_utc": params["decision_hour_utc"],
            **{f"volatility_{k}": v for k, v in block("volatility").items()},
            **{f"beta_{k}": v for k, v in block("beta").items()},
            **{f"universe_{k}": v for k, v in block("universe").items()},
            **dict(block("legs")),
            "gross_fraction": sizing["gross_fraction"],
            "sigma_target_annual": vol_target["sigma_target_annual"],
            "vol_lookback_days": vol_target["lookback_days"],
            "warmup_gross_fraction": vol_target["warmup_gross_fraction"],
            "annualisation_days": vol_target["annualisation_days"],
            "min_notional_default_usd": sizing["min_notional_default_usd"],
        }
        assert dict(load_preregistered(H7_DOC).primary_params) == flat

    def test_the_envelope_and_the_costs_are_h3s_files_unchanged(self) -> None:
        risk = yaml.safe_load((ROOT / "config" / "risk" / "h3.yaml").read_text(encoding="utf-8"))
        assert _h7()["envelope"] == risk["limits"]
        execution = yaml.safe_load((ROOT / "config" / "execution" / "h3_research.yaml").read_text(encoding="utf-8"))
        costs = load_preregistered(H7_DOC).costs
        model = execution["execution"]
        assert (costs["taker_fee"], costs["maker_fee"], costs["slippage"], costs["participation_cap"]) == (
            model["taker_fee_rate"],
            model["maker_fee_rate"],
            model["slippage_rate"],
            model["participation_cap"],
        )
        assert load_preregistered(H7_DOC).initial_equity_usd == model["initial_equity_usd"] == 10000
        assert costs["multipliers"] == [1.0, 2.0, 3.0], "the readings' 1×, 2× and 3× replays (proposal §4)"
        files = _h7()["config_files"]
        assert isinstance(files, dict)
        for path in (files["h7a"], files["execution"], files["risk"], *files["baselines"]):
            assert (ROOT / str(path)).is_file(), path

    def test_thresholds_and_kill_levels_are_h4s_with_h7s_t6_names(self) -> None:
        h7, h4 = load_preregistered(H7_DOC), load_preregistered(H4_DOC)
        assert dict(h7.kill_levels) == dict(h4.kill_levels)
        renamed = {"baseline_superiority", "sharpe_difference_ci_excludes_zero_vs"}
        assert {k: v for k, v in h7.thresholds.items() if k not in renamed} == {
            k: v for k, v in h4.thresholds.items() if k not in renamed
        }
        assert h7.thresholds["baseline_superiority"] == ["market_ew", "naive_lowvol"]
        assert h7.thresholds["sharpe_difference_ci_excludes_zero_vs"] == "naive_lowvol"
        thresholds = load_thresholds(H7_DOC, require_match=True)  # the gate's never-looser check
        assert thresholds.kill_levels["e6_plateau_score_min"] == 0.6 and thresholds.plateau_max_cliff_drop == 0.30

    def test_the_grid_is_the_dev_specs_and_its_warm_up_covers_every_point(self) -> None:
        assert load_preregistered(H7_DOC).grid_points() == H7_DEV_SPEC.points()
        block = _h7()["development_grid"]
        assert isinstance(block, dict)
        assert block["window"] == {
            "start": H7_DEV_SPEC.development_window_utc[0],
            "end": H7_DEV_SPEC.development_window_utc[1],
            "split": "train",
            "days": 1279,
        }
        start, end = H7_DEV_SPEC.development_window_ms()
        assert (end + 1 - start) // MS_PER_DAY == 1279
        assert block["hypothesis_id"] == "H7-dev" and block["trial_prefix"] == H7_DEV_SPEC.trial_prefix
        # (max(60, 60 + 1, 31) + 31) × 24, docs/HYPOTHESIS_H5.md §6's arithmetic at the grid's longest lookback;
        # tests/test_h7_dev_grid_runner.py computes every point's need from its configuration
        assert block["warmup_bars"] == 2400 >= (max(60, 60 + 1, 30 + 1) + 30 + 1) * 24 == 2208

    def test_the_count(self) -> None:
        budget = load_preregistered(H7_DOC).trial_budget
        rows = budget["forward_reading_rows"]
        assert rows == {"paper_trial": 1, "r12": 1, "r24": 3, "r36": 6}
        assert isinstance(rows, dict) and sum(rows.values()) == budget["planned_total"] == 11
        assert budget["count_all_at_draft"] == 88 and budget["n_at_gate"] == 88 + 11 == 99
        assert budget["ceiling"] == 20 and budget["n_at_ceiling"] == 88 + 20 == 108
        assert budget["t2_threshold_at_gate"] == 0.05
        readings = _h7()["readings"]
        assert isinstance(readings, dict)
        assert [len(readings[r]["rows"]) for r in ("r12", "r24", "r36")] == [1, 3, 6]

    def test_the_readings_windows_are_the_calendars(self) -> None:
        readings = _h7()["readings"]
        assert isinstance(readings, dict)
        for name, end, days in (
            ("r12", "2028-01-31T23:59:59.999Z", 365),
            ("r24", "2029-01-31T23:59:59.999Z", 731),
            ("r36", "2030-01-31T23:59:59.999Z", 1096),
        ):
            window = readings[name]["window"]
            assert window == {"start": "2027-02-01T00:00:00.000Z", "end": end, "days": days}, name
            assert (parse_utc(end) + 1 - FORWARD_START) // MS_PER_DAY == days
        forward = _h7()["forward_runs"]
        assert isinstance(forward, dict)
        warmup_start = parse_utc(str(forward["warmup_start"]))
        assert warmup_start == BOUNDARY + 1 and forward["warmup_bars"] == (FORWARD_START - warmup_start) // 3_600_000
        assert forward["warmup_bars"] == 108 * 24 == 2592

    def test_t2s_v_is_the_stricter_reading_recomputed_from_the_committed_rows(self) -> None:
        script = _evidence_script()
        _n, n_full, sd, skew, kurt = script.registry_inputs()
        fixed = _h7()["t2_variance"]
        assert isinstance(fixed, dict)
        assert (fixed["rows"], fixed["sd_annual"], fixed["v_annual"]) == (n_full, round(sd, 4), round(sd**2, 4))
        assert (n_full, f"{sd:.4f}", f"{sd**2:.4f}") == (47, "0.6267", "0.3928")
        periods = float(script.PERIODS)
        hours = 3.0 * periods  # the evidence's 36 months
        for n in range(99, 109):  # from the gate's count to the ceiling's
            registry = script.required_t2(n, sd**2 / periods, skew, kurt, hours)
            window = script.required_t2(n, 1.0 / hours, skew, kurt, hours)
            assert registry > window, n
        needs = {
            n: (
                round(script.required_t2(n, sd**2 / periods, skew, kurt, hours), 2),
                round(script.required_t2(n, 1.0 / hours, skew, kurt, hours), 2),
            )
            for n in (99, 108)
        }
        assert needs == {99: (2.54, 2.41), 108: (2.95, 2.82)}
        assert fixed["needs_at_n_99"] == {"registry": 2.54, "window": 2.41}
        assert fixed["needs_at_n_108"] == {"registry": 2.95, "window": 2.82}
        assert math.isclose(script.se_of(2.0 * periods) * 1.96, 1.386, abs_tol=0.005), "R24's T1, about 1.39"

    def test_the_open_questions_are_marked_pending_in_the_block(self) -> None:
        owner = _h7()["owner_decisions"]
        assert isinstance(owner, dict)
        assert owner["pending_owner"] == [f"q{i}" for i in range(1, 10)]
        section = _section("12")
        assert [int(q) for q in re.findall(r"\*\*Q(\d)\. ", section)] == list(range(1, 10))
        text = H7_DOC.read_text(encoding="utf-8")
        assert "pending_owner_q1" in text and "pending_owner_q5" in text and "pending_owner_q7" in text


class TestTheProse:
    def test_the_owners_words_are_the_proposals(self) -> None:
        proposal, doc = _flat(PROPOSAL.read_text(encoding="utf-8")), _flat(H7_DOC.read_text(encoding="utf-8"))
        for phrase in (
            '**«نه، توقف»** ("no, stop")',
            "«نگهبان داده‌های بعد از ۱۵ اکتبر ۲۰۲۶ ساخته شود؟»",
            '**«بله، بساز»** ("yes, build it")',
            '**«خب الان سیستم به اون بلوغ برای معامله رسیده؟»** ("so has the system now reached the maturity for '
            'trading?")',
            '**«یکاری کن که اوکی بشه»** ("do something so that it becomes OK")',
            '**«H7 را باز کن»** ("open H7")',
            "«H7 روی کدام داده تصمیم بگیرد؟»",
            '**«فقط داده‌ی آینده (پیشنهادی)»** ("forward data only (recommended)")',
            "«کدام سازوکار؟ (فقط یک پیکربندی قفل می‌شود)»",
            '**«ضد نوسان، β-خنثی (پیشنهادی)»** ("against volatility, β-neutral (recommended)")',
            "«نقطه‌ی پایان H7 چه باشد؟»",
            '**«معامله‌ی کوچک بعد از R24 (پیشنهادی)»** ("small trading after R24 (recommended)")',
            "which only the owner can settle (proposal §5.1 item 7)",
        ):
            assert phrase in doc, phrase
            assert phrase.replace("(proposal §5.1 item 7)", "(section 5.1 item 7)") in proposal, phrase
        # item 5's words break across a line in both files
        assert "«آزمون شکنندگی پیش از قفل (E6) روی کدام پنجره؟»" in doc and "«پنجره‌ی ۳٫۵ ساله (پیشنهادی)»" in doc
        assert (
            "«آزمون شکنندگی پیش از قفل (E6) روی کدام پنجره؟»" in proposal and "«پنجره‌ی ۳٫۵ ساله (پیشنهادی)»" in proposal
        )

    def test_the_forward_data_rule_is_the_proposals(self) -> None:
        proposal = _flat(PROPOSAL.read_text(encoding="utf-8"))
        rule = proposal.split("### 3.2 The rule that keeps the forward data clean")[1].split("### 3.3")[0]
        section = _section("6")
        for sentence in (
            "**No session fetches, opens or computes anything on a bar after 2026-10-15 before the freeze.**",
            "no daily file after 2026-10-17, no new listing or `exchangeInfo` snapshot, no price lookup, no statistic.",
            "**The forward window starts at the first 00:00 UTC on or after its earliest clean start, after the freeze "
            "tag.** The warm-up holds only bars after 2026-10-15, because the lock refuses a warm-up inside the test "
            "split.",
            "The frozen code reads the warm-up after the freeze.",
            "**Nothing frozen changes after the freeze.** The code, the configuration files, the risk and execution "
            "files, the readings and the dates stay as they are. A change ends that configuration's trial, which stays "
            "counted, and a new configuration's clock starts at its own freeze. Fixing the paper runner (not the "
            "strategy) changes no reading, because every reading is the harness's replay of the forward bars",
            "**Readings happen on fixed dates only** (R12, R24, R36). The paper trader's P&L is visible every day, "
            "because paper trading cannot run blind. Seeing it decides nothing, and only the stops of the frozen risk "
            "file act on it.",
        ):
            assert sentence in rule, sentence
            assert sentence in section, sentence
        assert (
            "The earliest start is **2027-02-01**, on 108 days of warm-up, and the latest freeze for that start is "
            "2027-01-31." in section
        )

    @pytest.mark.parametrize(
        ("in_the_document", "evidence_label", "cells"),
        [
            (
                "**24 to 62 %** of the time at a true Sharpe of 1",
                "development window, ρ 0.84",
                "|  97.9% |  87.4% |  62.2% |",
            ),
            (
                "**24 to 62 %** of the time at a true Sharpe of 1",
                "development window, ρ 0.96",
                "|  87.0% |  58.2% |  24.3% |",
            ),
            ("a zero-edge book passes R24 2.4 % of the time", "A small live at R24", "|   2.4% |  10.4% |  29.0% |"),
            (
                "nineteen years in twenty end above −8.2 %",
                "normal    |         5% |     10% |     0.0",
                "| +0.0% | -8.2% |",
            ),
            ("is reached in 3.4 % of years", "normal    |         5% |     10% |     0.0", "|       3.4% |"),
            ("the stop is reached in 29.7 % of years", "normal    |        10% |     10% |     0.0", "|      29.7% |"),
            (
                "it needs **2.54 against 2.41** at `N` = 99",
                "      forward, 36 months",
                "V registry  2.54 (E[max] 1.58) | V window  2.41",
            ),
            (
                "2.95 against 2.82 at `N` = 108",
                "      forward, 36 months",
                "V registry  2.95 (E[max] 1.60) | V window  2.82",
            ),
            ("on 108 days of warm-up", "    2027-02-01 (108 days of warm-up", "2026-10-16 → 2027-01-31)"),
        ],
    )
    def test_the_quoted_figures_are_in_the_evidence(
        self, in_the_document: str, evidence_label: str, cells: str
    ) -> None:
        assert in_the_document in _flat(H7_DOC.read_text(encoding="utf-8"))
        lines = [
            line
            for line in EVIDENCE.read_text(encoding="utf-8").splitlines()
            if line.startswith(evidence_label) or line.lstrip().startswith(evidence_label.strip())
        ]
        assert any(cells in line for line in lines), (evidence_label, lines)

    def test_the_draft_says_what_it_does_not_decide(self) -> None:
        head = _flat(H7_DOC.read_text(encoding="utf-8").split("## 0. ")[0])
        for phrase in (
            "**As a draft it admits no validation read and no forward read**",
            "**Where those sources do not settle a point, this draft does not settle it either: section 12 lists each "
            "such point as a question for the owner**",
            "**No number in this document is a result of any H7 strategy on any window**",
            "**If E6 fires on the development grid, H7 closes there at no counted trial, as H5 did**",
            "which must come by 2027-01-31 for the forward window to start on 2027-02-01",
        ):
            assert phrase in head, phrase
        assert "**this answer does not settle it**" in _section("0")
        assert "**If the answer is no, paper trading is the end point on this venue.**" in _section("10")


class TestTheMovedPins:
    """E-78 (2): the four pins that failed on E-78 (1), each predicted before the document existed (a grep of the tests
    for every glob of ``docs/HYPOTHESIS*``, ``*h7*`` and ``forward_window:``, and every use of ``H7`` as an id); none
    other failed. Each keeps its name and says why it moved."""

    MOVED = (
        ("tests/test_h7_proposal.py", "def test_no_document_record_or_configuration_for_h7("),
        ("tests/test_h7_proposal.py", "def test_the_family_guard_admits_it_as_a_train_only_trial("),
        ("tests/test_forward_window_declaration.py", "def test_every_existing_document_parses_exactly_as_before("),
        (
            "tests/test_forward_window_declaration.py",
            "def test_no_document_in_the_repository_declares_a_forward_window(",
        ),
    )

    def test_each_moved_pin_keeps_its_name_and_carries_its_reason(self) -> None:
        for path, anchor in self.MOVED:
            text = (ROOT / path).read_text(encoding="utf-8")
            assert text.count(anchor) == 1, anchor
            body = text.split(anchor)[1].split("\n    def ")[0]
            assert "Moved at E-78: this pinned" in body and "docs/HYPOTHESIS_H7.md" in body, anchor

    def test_the_comments_that_said_h7_has_no_document_are_reworded(self) -> None:
        guard = (ROOT / "tests" / "test_forward_data_guard.py").read_text(encoding="utf-8")
        assert "and H7, which has no document." not in guard and "and H7, a draft since E-78." in guard
        declaration = (ROOT / "tests" / "test_forward_window_declaration.py").read_text(encoding="utf-8")
        assert "# opened on 2026-11-25, and no document until its freeze" not in declaration
        assert "# opened 2026-11-25; a draft since E-78, governing nothing" in declaration
