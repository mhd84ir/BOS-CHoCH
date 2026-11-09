"""E-59: the errata of family H3's gate record (2026-11-09).

``docs/decisions/gate_c_h3.md`` §4 says that §9's campaign order was kept and that the burn-in grid was run before the
freeze; §5 says that H3b's cliffs all sit on one edge. Neither holds as written. The record is not edited: errata E6 of
``docs/HYPOTHESIS_H3_ERRATA.md`` records the step of the binding order that was never run (the burn-in grid, so that
H3b's 19 decision-window grid trials were spent out of order), and ``docs/decisions/gate_c_h3_errata.md`` corrects the
record's statements (G1, G2). The tests pin the two errata, the sentences they quote where they stand in the record and
in the frozen document, and the committed facts they rest on: no train-only grid row under ``H3`` or ``H3-dev``, the 19
validation-reading grid rows, the four cliffs of ``E6.json``, and the dated E-59 block of the closing record. No data,
no ``CTS_DATA_DIR``, no network, no registry written.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import statistics
from collections import Counter
from pathlib import Path
from typing import Any

import pytest

from cts.backtest.splits import ROOT, hypothesis_sha256, recorded_hypothesis_sha256
from cts.validation.registry import TrialRecord, load_historical_trials, registered_trial_files

H3_DOC = ROOT / "docs" / "HYPOTHESIS_H3.md"
H3_RECORD = ROOT / "config" / "preregistration_h3.json"
H3_ERRATA = ROOT / "docs" / "HYPOTHESIS_H3_ERRATA.md"
GATE = ROOT / "docs" / "decisions" / "gate_c_h3.md"
GATE_ERRATA = ROOT / "docs" / "decisions" / "gate_c_h3_errata.md"
EVIDENCE = ROOT / "docs" / "decisions" / "gate_c_h3_evidence"
CLOSURE = ROOT / "docs" / "decisions" / "program_closure.md"
README = ROOT / "README.md"
PROTOCOL = ROOT / "docs" / "BACKTEST_PROTOCOL.md"
H3_DEV_ROWS = ROOT / "config" / "registered_trials_h3_dev.json"
H3_CAMPAIGN_ROWS = ROOT / "config" / "registered_trials_h3_decision_2026-11-03.json"
CAMPAIGN_E46 = ROOT / "docs" / "HYPOTHESIS_H3_calibration" / "campaign_e46.txt"

#: The frozen document's hash (config/preregistration_h3.json); E-59 edits nothing of it.
H3_FROZEN_SHA256 = "b26f0299f32de13abaf32cd946202b9a9a6c73c10b60f04d9608bd36a176f62b"
#: Entries E1–E5 of the errata file, from "## E1 — " to "## E6 — ", as they stood on main before E-59.
ERRATA_E1_TO_E5_SHA256 = "5124caa869d71c50d958942d99eca7e07bd66732a6c24bcaec3dd2135af1c88b"
#: The closing record up to its E-59 block, as E-57 left it.
CLOSURE_BEFORE_E59_SHA256 = "fbc6e4f7d0cdef24e5233c8411714d9949e667d42889191bfd5c6eb4cd318037"

#: docs/HYPOTHESIS_H3.md §9, the sentence that sends an out-of-order run to the errata.
ORDER = (
    "**Campaign order (binding; a run spent out of order is a protocol violation recorded in the errata and still "
    "counted):** E0 → the two decision runs → E2 → E1 → E3 → E8 → E9 → baselines and cost re-runs → E4 (T6) → E5 "
    "(regimes, years) → the burn-in grid (E6 kill only) → the decision-window grid of one variant → E6/T7 → inverted "
    "runs (T10) → E7 (T1, T2, T11) → the gate."
)
#: docs/decisions/gate_c_h3.md §4, the closing paragraph (lines 113–115): entry G1.
G1_ORDER_KEPT = (
    "The campaign order of §9 was kept: E0 → the two decision runs → E2 → E1 → E3 → E8 → E9 → baselines and cost "
    "re-runs → E4 → E5 → the decision-window grid of the one qualifying variant → E6 → (no inverted run) → E7 → the "
    "gate."
)
G1_GRID_RUN = (
    "The burn-in grid (E6 kill only, train-only, not counted) was run before the freeze "
    "(`docs/HYPOTHESIS_H3_calibration/campaign_e46.txt`)."
)
#: docs/decisions/gate_c_h3.md §5 (lines 148–149): entry G2.
G2_SAME_EDGE = (
    "The cliffs all sit on the same edge: at every lookback the step from `top_n` 30 to 40 drops the Sharpe by 31–37 % "
    "of the maximum, and the 1-day row is the weakest throughout."
)

LOOKBACKS, TOP_NS, QUANTILES = (1, 3, 7), (20, 30, 40), (20, 30)


def _text(path: Path) -> str:
    """The file on one line; a blockquote's leading ``> `` is dropped so that a quoted sentence reads as its source."""
    lines = path.read_text(encoding="utf-8").splitlines()
    return " ".join(" ".join(line.removeprefix("> ") for line in lines).split())


def _lines(path: Path, first: int, last: int) -> str:
    return " ".join(" ".join(path.read_text(encoding="utf-8").splitlines()[first - 1 : last]).split())


def _h3_rows(records: list[TrialRecord]) -> list[TrialRecord]:
    return [r for r in records if r.hypothesis_id in ("H3", "H3-dev")]


def _e6_of_h3b() -> tuple[list[tuple[tuple[str, str], float]], dict[str, float], dict[str, Any]]:
    """H3b's result of ``E6.json``: the cliffs as ((from, to), drop), the 18 grid Sharpes, and the ``values`` block."""
    payload = json.loads((EVIDENCE / "E6.json").read_text(encoding="utf-8"))
    (h3b,) = [r for r in payload["results"] if r["variant"] == "rank_carry_buffered"]
    assert h3b["status"] == "kill" and h3b["kill_reasons"] == ["4 cliff(s) larger than 30% of the maximum"]
    values: dict[str, Any] = h3b["values"]
    cliffs = [((str(a), str(b)), float(drop)) for a, b, drop in values["cliffs"]]
    sharpes = {str(k): float(v) for k, v in values["grid_sharpes"].items()}
    return cliffs, sharpes, values


class TestErrataE6:
    """docs/HYPOTHESIS_H3_ERRATA.md: the entry for the step of §9's order that was never run."""

    def test_e6_follows_e5_and_e1_to_e5_are_untouched(self) -> None:
        raw = H3_ERRATA.read_text(encoding="utf-8")
        headings = [line for line in raw.splitlines() if line.startswith("## ")]
        assert [h.split(" — ")[0] for h in headings] == ["## E1", "## E2", "## E3", "## E4", "## E5", "## E6"]
        assert headings[5].startswith("## E6 — 2026-11-09 — The burn-in grid of §9's binding order was never run")
        earlier = raw[raw.index("## E1 — ") : raw.index("## E6 — ")]
        assert hashlib.sha256(earlier.encode("utf-8")).hexdigest() == ERRATA_E1_TO_E5_SHA256, "E1–E5 stay as written"
        header = " ".join(raw[: raw.index("## E1 — ")].split())
        assert "every later entry is dated and added by its own commit. *Added 2026-11-09 (task E-59" in header
        assert "`docs/decisions/gate_c_h3_errata.md`" in header

    def test_e6_has_the_form_of_e4_and_e5(self) -> None:
        text = _text(H3_ERRATA)
        entry = text[text.index("## E6 — 2026-11-09") :]
        labels = (
            "**Pre-registered text (§2; §8; §9).**",
            "**What happened (",
            "**What was and was not read.**",
            "**Cause (",
            "**Reason the trials stay in the registry.**",
            "**Why the burn-in grid is not run now.**",
            "**Measured effect.**",
        )
        positions = [entry.index(label) for label in labels]
        assert positions == sorted(positions), "the labels of E4 and E5 in their order, and why no grid is run now"
        for phrase in (
            "On the verdict: **FAIL for both variants stands in every branch.**",
            "On the count: nothing is removed.",
            "On H3's content:",
            "On the record:",
            "a fresh registry's `count_all()` stays 88 (275 rows across all splits)",
            "whether the kill E6 would have fired there for H3b is not known",
            "`docs/decisions/gate_c_h3_errata.md` (G1)",
            "Whether to make one is the user's decision",
        ):
            assert phrase in entry, phrase

    def test_e6_quotes_the_frozen_document_as_it_stands(self) -> None:
        document, entry = _text(H3_DOC), _text(H3_ERRATA)
        entry = entry[entry.index("## E6 — 2026-11-09") :]
        for quoted in (
            ORDER,
            "First on the **burn-in** (36 train-only trials, not counted)",
            "(E6 on the burn-in is a kill only; six months cannot pass T7)",
            "E6 plateau | plateau score < 0.6 or any cliff, on the burn-in grid (kill only) and on the decision-window "
            "grid",
            "the burn-in grid (36, before any decision-window grid)",
            "the burn-in grid was not spent, sheet item C14",
            "never used to choose a configuration",
        ):
            assert quoted in document and quoted in entry, quoted
        assert ORDER in _lines(H3_DOC, 1006, 1009), "§9, where the gate record's errata cite it"
        assert G1_ORDER_KEPT.split(":")[0] in entry and G1_GRID_RUN.split(" (`docs")[0] in entry

    def test_the_frozen_document_still_matches_its_record(self) -> None:
        assert hypothesis_sha256(H3_DOC) == recorded_hypothesis_sha256(H3_RECORD) == H3_FROZEN_SHA256


class TestTheGateRecordsErrata:
    """docs/decisions/gate_c_h3_errata.md: the record stays as written and its two statements are corrected here."""

    def test_the_header_and_the_two_entries(self) -> None:
        raw = GATE_ERRATA.read_text(encoding="utf-8")
        assert raw.startswith("# Errata to `docs/decisions/gate_c_h3.md` (Gate C of family H3)\n")
        headings = [line for line in raw.splitlines() if line.startswith("## ")]
        assert len(headings) == 2
        assert headings[0].startswith("## G1 — 2026-11-09 — §4's closing paragraph:")
        assert headings[1].startswith('## G2 — 2026-11-09 — §5\'s "same edge" sentence:')
        text = _text(GATE_ERRATA)
        header = text[: text.index("## G1 — ")]
        for phrase in (
            "**is not edited**",
            "FAIL for both variants, H3a at E4 and E7, H3b at E6 and E7",
            "`docs/decisions/h6_proposal.md` §1 item 5 (2026-11-07)",
            "`docs/decisions/program_closure.md` §9 (E-58, 2026-11-08)",
            "On 2026-11-09 the user said «ادامه بده»",
            "item 3 was more than wording",
        ):
            assert phrase in header, phrase
        for entry in (text[text.index("## G1 — ") : text.index("## G2 — ")], text[text.index("## G2 — ") :]):
            labels = (
                "**Recorded text (",
                "**What is the case",
                "**Effect.**",
                "**Other statements of the record that depend on it.**",
                "**Where the same statement is repeated.**",
            )
            positions = [entry.index(label) for label in labels]
            assert positions == sorted(positions)

    def test_g1_carries_both_sentences_and_points_to_errata_e6(self) -> None:
        text = _text(GATE_ERRATA)
        g1 = text[text.index("## G1 — ") : text.index("## G2 — ")]
        assert "**Recorded text (§4, the closing paragraph, lines 113–115).**" in g1
        assert f"{G1_ORDER_KEPT} {G1_GRID_RUN}" in g1
        for phrase in (
            "Both sentences are wrong as written.",
            "**The burn-in grid was not run before the freeze, or at any time.**",
            "**The order of §9 was not kept.**",
            "a protocol violation recorded in the errata and still counted",
            "**errata E6 of `docs/HYPOTHESIS_H3_ERRATA.md`**",
            "None on the decision or on any number of the gate.",
            "87 at the gate, 88 today",
        ):
            assert phrase in g1, phrase

    def test_g2_carries_the_sentence_and_the_files_digits(self) -> None:
        text = _text(GATE_ERRATA)
        g2 = text[text.index("## G2 — ") :]
        assert "**Recorded text (§5, the paragraph under the grid table, lines 148–149).**" in g2
        assert G2_SAME_EDGE in g2
        for digits in ("0.3373297926059778", "0.35075954716005175", "0.3645102261770887", "0.3140171086614382"):
            assert digits in g2, digits
        for phrase in ("**18.6 %**", "**23.8 %**", "**21.4 %**", "None on any value, kill or verdict."):
            assert phrase in g2, phrase

    def test_the_gate_record_still_reads_as_the_errata_quote_it(self) -> None:
        """The record is not edited: both statements stand where the errata cite them."""
        assert f"{G1_ORDER_KEPT} {G1_GRID_RUN}" == _lines(GATE, 113, 115)
        assert G2_SAME_EDGE in _lines(GATE, 148, 149)
        opening = _lines(GATE, 12, 13)
        assert "what deviated during the campaign is in `docs/HYPOTHESIS_H3_ERRATA.md` E4 and E5" in opening
        assert "cliff at `top_n` 30 → 40 at every lookback (T7)" in _lines(GATE, 240, 241)
        assert "1/30/20 → 3/30/20 33.7 %" in _lines(GATE, 108, 108), "§4's own E6 row lists the lookback cliff"
        assert "E-59" not in GATE.read_text(encoding="utf-8")


class TestNoBurnInGridOfH3Exists:
    """The committed rows: H3's burn-in grid was never spent, and its decision-window grid was."""

    def test_no_train_only_grid_row_under_h3_in_any_committed_row_file(self) -> None:
        records = [r for path in registered_trial_files() for r in load_historical_trials(path)]
        assert len(records) == 275
        train_only_grid = Counter(r.hypothesis_id for r in records if r.purpose == "plateau" and not r.reads_validation)
        # the check has bite: the two later families ran their burn-in grids before their freezes
        assert train_only_grid == {"H4-dev": 36, "H5-dev": 36}
        h3 = _h3_rows(records)
        assert len(h3) == 48 + 35
        assert all(r.reads_validation for r in h3 if r.purpose == "plateau")
        assert not any(r.purpose == "plateau" for r in h3 if r.hypothesis_id == "H3-dev")

    def test_the_development_file_has_no_grid_row(self) -> None:
        records = load_historical_trials(H3_DEV_ROWS)
        assert all(r.hypothesis_id == "H3-dev" and not r.reads_validation for r in records)
        assert Counter(r.purpose for r in records) == {
            "calibration": 24,
            "preflight": 5,
            "cost_sensitivity": 4,
            "baseline": 1,
        }

    def test_the_decision_campaign_has_19_validation_reading_grid_rows(self) -> None:
        records = load_historical_trials(H3_CAMPAIGN_ROWS)
        grid = [r for r in records if r.purpose == "plateau"]
        assert len(records) == 47 and len(grid) == 19
        assert all(r.hypothesis_id == "H3" and r.reads_validation and r.split == "train+validation" for r in grid)
        assert all(r.trial_id.startswith("h3r2-grid-h3b-") for r in grid), "H3b's grid only"
        assert Counter(r.status for r in grid) == {"completed": 18, "failed": 1}
        assert min(r.created_utc for r in grid) == "2026-11-01T21:02:21Z"

    def test_the_grid_rows_sit_in_rule_r2s_spread(self) -> None:
        """Errata E6, the count: sd 0.613 over the 28 base rows, 0.633 over the 46 completed rows (rule R2's V)."""
        completed = [r for r in load_historical_trials(H3_CAMPAIGN_ROWS) if r.status == "completed"]
        sharpes = {r.trial_id: float(r.metrics["sharpe_naive"]) for r in completed if r.metrics is not None}
        base = [s for r in completed if r.purpose != "plateau" for s in [sharpes[r.trial_id]]]
        assert (len(base), len(sharpes)) == (28, 46)
        assert statistics.stdev(base) == pytest.approx(0.613, abs=5e-4)
        assert statistics.stdev(sharpes.values()) == pytest.approx(0.633, abs=5e-4)

    def test_the_registry_export_of_the_campaign_has_no_train_only_grid_row(self) -> None:
        with gzip.open(EVIDENCE / "registry_export.json.gz", "rt", encoding="utf-8") as fh:
            rows = json.load(fh)["trials"]
        assert len(rows) == 123
        h3_grid = [r for r in rows if r["hypothesis_id"] in ("H3", "H3-dev") and r["purpose"] == "plateau"]
        assert len(h3_grid) == 19 and all(r["reads_validation"] and r["hypothesis_id"] == "H3" for r in h3_grid)

    def test_the_cited_logs_say_what_the_errata_say(self) -> None:
        e46 = CAMPAIGN_E46.read_text(encoding="utf-8").splitlines()
        assert e46[172] == "### E6 (H3a) — Parameter fragility (18-point grid): **SKIPPED**"
        assert e46[201] == "### E6 (H3b) — Parameter fragility (18-point grid): **SKIPPED**"
        for name in ("dry_run_2026-10-31.txt", "dry_run_resume_2026-11-02.txt"):
            log = (EVIDENCE / "campaign_logs" / name).read_text(encoding="utf-8")
            assert "window 2021-02-01T00:00:00.000Z → 2025-05-31T23:59:59.999Z" in log, name
            assert "36 grid and 2 inverted trials conditional on survival" in log, name
            assert "2020-" not in log, "no run of the decision campaign is on the burn-in"


class TestTheFourCliffs:
    """docs/decisions/gate_c_h3_evidence/E6.json: three cliffs on ``top_n`` 30 → 40 and one on the lookback axis."""

    def test_one_cliff_on_the_lookback_axis_and_three_on_top_n_30_to_40(self) -> None:
        cliffs, _, _ = _e6_of_h3b()
        assert [pair for pair, _ in cliffs] == [
            ("1/30/20", "3/30/20"),
            ("1/30/30", "1/40/30"),
            ("3/30/20", "3/40/20"),
            ("7/30/20", "7/40/20"),
        ]
        assert [drop for _, drop in cliffs] == pytest.approx(
            [0.3373297926059778, 0.35075954716005175, 0.3645102261770887, 0.3140171086614382], abs=1e-15
        )
        axes = []
        for (a, b), _ in cliffs:
            (axis,) = [i for i, (x, y) in enumerate(zip(a.split("/"), b.split("/"), strict=True)) if x != y]
            axes.append(("lookback", "top_n", "quantile")[axis])
        assert axes == ["lookback", "top_n", "top_n", "top_n"]
        on_top_n = [pair for pair, _ in cliffs[1:]]
        assert sorted(a.split("/")[0] for a, _ in on_top_n) == ["1", "3", "7"], "one per lookback"
        assert [(a.split("/")[1], b.split("/")[1]) for a, b in on_top_n] == [("30", "40")] * 3

    def test_the_other_three_30_to_40_steps_are_below_the_level(self) -> None:
        cliffs, sharpes, values = _e6_of_h3b()
        maximum = max(sharpes.values())
        assert len(sharpes) == 18 and maximum == sharpes["7/30/20"] == pytest.approx(1.9025641801514745, abs=1e-15)
        assert values["max_adjacent_drop"] == pytest.approx(0.3645102261770887, abs=1e-15)
        assert values["plateau_score"] == pytest.approx(0.6904398943293693, abs=1e-15)

        def drop(a: str, b: str) -> float:
            return abs(sharpes[a] - sharpes[b]) / maximum

        steps = {(lb, q): drop(f"{lb}/30/{q}", f"{lb}/40/{q}") for lb in LOOKBACKS for q in QUANTILES}
        assert {k for k, v in steps.items() if v > 0.30} == {(1, 30), (3, 20), (7, 20)}
        assert steps[(1, 20)] == pytest.approx(0.186, abs=5e-4)
        assert steps[(3, 30)] == pytest.approx(0.238, abs=5e-4)
        assert steps[(7, 30)] == pytest.approx(0.214, abs=5e-4)
        # every adjacent pair of the grid, one axis at a time: 12 + 12 + 9, and the four cliffs are the only ones
        pairs = [(f"{a}/{n}/{q}", f"{b}/{n}/{q}") for a, b in ((1, 3), (3, 7)) for n in TOP_NS for q in QUANTILES]
        pairs += [
            (f"{m}/{a}/{q}", f"{m}/{b}/{q}") for a, b in ((20, 30), (30, 40)) for m in LOOKBACKS for q in QUANTILES
        ]
        pairs += [(f"{lb}/{n}/20", f"{lb}/{n}/30") for lb in LOOKBACKS for n in TOP_NS]
        assert len(pairs) == 33
        assert sorted(p for p in pairs if drop(*p) > 0.30) == sorted(pair for pair, _ in cliffs)
        # the sentence's last clause holds: the 1-day row is the lowest of its column at all six columns
        for n in TOP_NS:
            for q in QUANTILES:
                assert sharpes[f"1/{n}/{q}"] < min(sharpes[f"3/{n}/{q}"], sharpes[f"7/{n}/{q}"]), (n, q)


class TestTheClosingRecordAndThePointers:
    """The dated E-59 block of docs/decisions/program_closure.md §9, and one sentence in the README and the protocol."""

    def test_the_e59_block_is_appended_and_nothing_above_it_changed(self) -> None:
        raw = CLOSURE.read_text(encoding="utf-8")
        marker = "**E-59 (2026-11-09).**"
        assert raw.count(marker) == 1 and raw.index("**E-57 (2026-11-08).**") < raw.index(marker)
        assert hashlib.sha256(raw[: raw.index(marker)].encode("utf-8")).hexdigest() == CLOSURE_BEFORE_E59_SHA256
        assert raw.splitlines()[2].startswith("**Status: DECIDED (E-58, 2026-11-08).**")
        block = " ".join(raw[raw.index(marker) :].split())
        for phrase in (
            "Items 3 and 7 now have their errata",
            "`docs/decisions/gate_c_h3_errata.md` (G1 for item 3, G2 for item 7)",
            "errata E6 of `docs/HYPOTHESIS_H3_ERRATA.md`",
            "`gate_c_h3.md` itself is not edited",
            "**Item 3 was more than wording.**",
            "a protocol violation recorded in the errata and still counted",
            "**Nothing above this block changes.**",
            "H3 is FAIL for both variants in every branch",
            "rule R1's count stays 88 with 275 rows on a fresh registry",
            "the test split stays locked",
            "The proposal's parenthetical (its §1 item 5) stays as its text.",
        ):
            assert phrase in block, phrase

    def test_the_readme_and_the_protocol_point_to_the_errata(self) -> None:
        readme = _text(README)
        outcome = readme[readme.index("**Outcome (2026-11-03).**") :]
        outcome = outcome[: outcome.index("H3 is closed under `docs/HYPOTHESIS_H3.md` §11")]
        protocol = _text(PROTOCOL)
        campaign = protocol[protocol.index("For family H3 the campaign is") :]
        campaign = campaign[: campaign.index("**The runner is family-aware since E-52a (2026-11-04).**")]
        for paragraph in (outcome, campaign):
            assert "`docs/HYPOTHESIS_H3_ERRATA.md` E4 and E5" in paragraph
            assert "E-59" in paragraph and "E6" in paragraph
            assert "`docs/decisions/gate_c_h3_errata.md`" in paragraph
            assert "19 decision-window grid trials were spent out of order" in paragraph
