"""E-68: the erratum of family H1's gate record (2026-11-11).

Three tear sheets of ``docs/decisions/gate_c_evidence/`` end with a link to a PNG of their own name that the directory
does not hold and never held (``docs/QUALITY_AUDIT.md`` D4). The record and its evidence are not edited:
``docs/decisions/gate_c_errata.md`` (G1) records the links, what is the case and the effect, which is none. The tests
pin the erratum, the links where they stand, the directory as the erratum describes it, the facts it rests on (no
per-bar series in the evidence, the gate's FAIL and its count) and that the protected files are unchanged. No data, no
``CTS_DATA_DIR``, no network, no registry written, no image made.
"""

from __future__ import annotations

import hashlib
import inspect
import json
import re
from pathlib import Path
from typing import Any

from cts.analytics import tearsheet
from cts.backtest.splits import ROOT
from cts.validation.registry import load_historical_trials, registered_trial_files

GATE = ROOT / "docs" / "decisions" / "gate_c.md"
GATE_ERRATA = ROOT / "docs" / "decisions" / "gate_c_errata.md"
EVIDENCE = ROOT / "docs" / "decisions" / "gate_c_evidence"
DECISIONS = ROOT / "config" / "family_decisions.json"

#: the three tear sheets whose last line links a missing image, with that line's number
BROKEN = {
    "s4-base-buy_hold-1x.md": 75,
    "s4-base-donchian_20_55-1x.md": 76,
    "s4-base-tsm_12_1_long_short-1x.md": 75,
}
#: the two images the directory holds, with their sizes in bytes
IMAGES = {"s4-h1a-1x.png": 114_764, "s4-h1b-1x.png": 113_003}
#: the protected files the erratum rests on, as they stood on main 0b03fe9; E-68 edits none of them
PROTECTED_SHA256 = {
    "gate_c.md": "6324de55343126ee80874e31ed0c4a72de6af08aac9c995b4b1faf95734d5321",
    "gate_c_evidence/s4-base-buy_hold-1x.md": "316abb160a43d7dee11a08f140e4379cf6cad511ce4e63ec3b536762a724153d",
    "gate_c_evidence/s4-base-donchian_20_55-1x.md": "0411cff63b9eae30a423148eae1d80e65951bc6722eee029d0576816c5aa3914",
    "gate_c_evidence/s4-base-tsm_12_1_long_short-1x.md": (
        "e34107bafecfbf0f6f8af9c38b9cd55a479c614f05ec349a2825753f05dbeadb"
    ),
    "gate_c_evidence/s4-h1a-1x.md": "7924186d0212279594af16303bc162aba0f19cff09b32f80e9f4fcc34a414bbf",
    "gate_c_evidence/s4-h1b-1x.md": "0652450fb6aa4b892f2cc5c8ac0ad4e42835899d25d848d7bb8a450a80c083c1",
    "gate_c_evidence/summary.md": "51d297b030b2de415b128e00dbeaa5075d8696082b4840ecb0e3e93f4bf7e501",
    "gate_c_evidence/s4-h1a-1x.png": "8edb30f049603b3126fa8d8f72053df89bbf6fef6ec9248bae961039b232323f",
    "gate_c_evidence/s4-h1b-1x.png": "8dad11506011e266d63408a43743bfec41e6db9c13f3dc8424506e26ca6eee3d",
}
#: docs/decisions/gate_c.md line 21, the evidence row
EVIDENCE_ROW = (
    "| Evidence | `docs/decisions/gate_c_evidence/` (summary, E0–E7 JSON, gate inputs, gate report, registry export, "
    "tear sheets) |"
)
IMAGE_LINK = re.compile(r"!\[[^\]]*\]\(([^)]+)\)")


def _text(path: Path) -> str:
    """The file on one line; a blockquote's leading ``>`` is dropped so that a quoted line reads as its source."""
    lines = path.read_text(encoding="utf-8").splitlines()
    return " ".join(" ".join(line.removeprefix(">").strip() for line in lines).split())


def _link_line(name: str) -> str:
    return f"![tear sheet]({name.removesuffix('.md')}.png)"


def _walk(value: Any) -> list[Any]:
    """Every list nested anywhere in a JSON value."""
    if isinstance(value, list):
        return [value, *(x for item in value for x in _walk(item))]
    if isinstance(value, dict):
        return [x for item in value.values() for x in _walk(item)]
    return []


class TestTheErratum:
    """docs/decisions/gate_c_errata.md: the header and entry G1, in the form of gate_c_h3_errata.md."""

    def test_the_header_and_the_one_entry(self) -> None:
        raw = GATE_ERRATA.read_text(encoding="utf-8")
        assert raw.startswith("# Errata to `docs/decisions/gate_c.md` (Gate C of family H1)\n")
        headings = [line for line in raw.splitlines() if line.startswith("## ")]
        assert headings == [
            "## G1 — 2026-11-11 — three tear sheets of the evidence link a PNG that was never committed"
        ]
        text = _text(GATE_ERRATA)
        header = text[: text.index("## G1 — ")]
        for phrase in (
            "**is not edited**, and neither is any file of its evidence directory",
            "FAIL for both variants, H1a `leg_following` and H1b `bos_entry_choch_exit`, both killed at E1",
            "rule R1's count was 37 validation-reading trials of H1 at the gate and is 88 across the program today",
            "Line numbers are those of the files on main at `0b03fe9`",
            "(`docs/QUALITY_AUDIT.md`, finding D4,",
            "remaining work item 10",
            'On 2026-11-11 the owner said «کار های باقی مانده را انجام بده تا تمام شود» ("do the remaining tasks '
            'until it is finished")',
            "relayed by the orchestrator session",
            "nothing was run, no image was produced, no market data was read and no registry was written",
        ):
            assert phrase in header, phrase
        g1 = text[text.index("## G1 — ") :]
        labels = (
            "**Recorded text (",
            "**What is the case",
            "**Effect.**",
            "**Other statements of the record that depend on it.**",
            "**Where the same statement is repeated.**",
        )
        positions = [g1.index(label) for label in labels]
        assert positions == sorted(positions)

    def test_g1_quotes_each_link_with_its_file_and_line(self) -> None:
        g1 = _text(GATE_ERRATA)
        g1 = g1[g1.index("## G1 — ") :]
        for name, line in BROKEN.items():
            assert f"`{name}`, line {line}: `{_link_line(name)}`" in g1, name
        assert EVIDENCE_ROW.split("(", 1)[1].removesuffix(") |") in g1, "the evidence row, quoted"

    def test_g1_states_the_facts_and_the_effect(self) -> None:
        g1 = _text(GATE_ERRATA)
        g1 = g1[g1.index("## G1 — ") :]
        for phrase in (
            "The three images are not in the tree and never were.",
            "`git log --all` over each of the three paths, and over any path ending in its file name, lists no commit",
            "The directory was added in one commit, `08db87f`",
            "it holds 21 files, of which two are images, `s4-h1a-1x.png` (114,764 bytes) and `s4-h1b-1x.png` "
            "(113,003 bytes), the only two PNGs in the repository's history",
            "the `.gitignore` of `08db87f` ignores `/output/` and `/artifacts/`",
            "The evidence holds five of the seven markdown files and two of the seven images.",
            "The tear sheets of `s4-base-flat-1x` and `s4-base-tsm_12_1_long_flat-1x` were not copied in either form",
            "Every number of the three tear sheets is in their markdown, complete",
            "What only the image showed is the shape of the paths",
            "**Could they still be produced.** Not from what is committed.",
            "no per-bar series, so the panels cannot be redrawn from it",
            "the family guards refuse since E-60",
            "E-68 runs nothing, and no image is made.",
            "**Effect.** None on the decision or on any number of the gate or of the record.",
            "No kill, gate test or count reads a tear sheet's image",
            "a fresh registry counts 88 / 275",
            "`docs/decisions/status_audit_2026-10-23.md` (line 17)",
            "`docs/QUALITY_AUDIT.md` D4 gives the place as `s4-base-*.md:75`",
            "the link of `s4-base-donchian_20_55-1x.md` is at line 76, the file's last",
        ):
            assert phrase in g1, phrase


class TestTheEvidenceAsTheErratumDescribesIt:
    """The committed directory, its links, and what the tear sheets and the run summary hold."""

    def test_the_three_links_stand_where_g1_quotes_them_and_point_to_no_file(self) -> None:
        for name, line in BROKEN.items():
            lines = (EVIDENCE / name).read_text(encoding="utf-8").splitlines()
            assert len(lines) == line and lines[line - 1] == _link_line(name), name
            assert not (EVIDENCE / f"{name.removesuffix('.md')}.png").exists(), name

    def test_every_image_link_of_the_evidence_and_which_resolve(self) -> None:
        links = {
            path.name: IMAGE_LINK.findall(path.read_text(encoding="utf-8")) for path in sorted(EVIDENCE.glob("*.md"))
        }
        assert links == {
            "s4-base-buy_hold-1x.md": ["s4-base-buy_hold-1x.png"],
            "s4-base-donchian_20_55-1x.md": ["s4-base-donchian_20_55-1x.png"],
            "s4-base-tsm_12_1_long_short-1x.md": ["s4-base-tsm_12_1_long_short-1x.png"],
            "s4-h1a-1x.md": ["s4-h1a-1x.png"],
            "s4-h1b-1x.md": ["s4-h1b-1x.png"],
            "summary.md": [],
        }
        resolved = {target for targets in links.values() for target in targets if (EVIDENCE / target).is_file()}
        assert resolved == set(IMAGES)

    def test_the_directory_holds_21_files_and_two_images(self) -> None:
        files = sorted(path.name for path in EVIDENCE.iterdir())
        assert len(files) == 21 and all((EVIDENCE / name).is_file() for name in files)
        assert {name: (EVIDENCE / name).stat().st_size for name in files if name.endswith(".png")} == IMAGES
        tear_sheets = [name for name in files if name.startswith("s4-") and name.endswith(".md")]
        assert tear_sheets == sorted([*BROKEN, "s4-h1a-1x.md", "s4-h1b-1x.md"]), "five of the seven 1× tear sheets"
        assert not any("flat" in name for name in tear_sheets), "neither the flat nor the long/flat baseline"

    def test_the_markdown_carries_every_number_and_the_image_only_its_panels(self) -> None:
        for name in BROKEN:
            text = (EVIDENCE / name).read_text(encoding="utf-8")
            for heading in (
                "## Headline (",
                "## Bootstrap intervals (",
                "Max-drawdown bootstrap (USD, block 16)",
                "## By direction",
                "## By regime (",
                "## Autocorrelation diagnostic (to 7 days)",
                "Ljung–Box Q(24) =",
            ):
                assert heading in text, (name, heading)
        source = inspect.getsource(tearsheet.render_png)
        titles = re.findall(r'set_title\("([^"]+)"\)', source)
        assert titles == [
            "Equity (USD)",
            "Drawdown (fraction of peak)",
            "Hourly simple returns",
            "Autocorrelation to 168 lags",
        ]
        assert "png_name=png.name" in inspect.getsource(tearsheet.write_tearsheet), "the link names the PNG beside it"

    def test_the_run_summary_keeps_no_per_bar_series(self) -> None:
        runs = json.loads((EVIDENCE / "runs.json").read_text(encoding="utf-8"))
        assert len(runs) == 29
        assert all(
            set(run) == {"cost_multiplier", "metrics", "reused", "strategy_id", "trial_id"} for run in runs.values()
        )
        assert _walk(runs) == [], "no list anywhere: aggregated metrics only"


class TestTheDecisionAndTheRecordStand:
    """The effect is none: the gate's FAIL and count, the decided family, and the protected files unchanged."""

    def test_the_gate_report_is_fail_for_both_variants_on_37_trials(self) -> None:
        report = json.loads((EVIDENCE / "gate_report.json").read_text(encoding="utf-8"))
        assert report["gate_c"] == "FAIL"
        assert {v["variant"]: (v["passed"], v["trial_count"]) for v in report["variants"]} == {
            "leg_following": (False, 37),
            "bos_entry_choch_exit": (False, 37),
        }
        decided = json.loads(DECISIONS.read_text(encoding="utf-8"))["families"]["H1"]
        assert decided["decision"] == "FAIL" and decided["record"] == "docs/decisions/gate_c.md"

    def test_a_fresh_registry_restores_275_rows_88_of_them_reading_validation(self) -> None:
        records = [r for path in registered_trial_files() for r in load_historical_trials(path)]
        assert len(records) == 275
        assert sum(r.reads_validation for r in records) == 88

    def test_the_protected_files_are_unchanged(self) -> None:
        root = ROOT / "docs" / "decisions"
        observed = {rel: hashlib.sha256((root / rel).read_bytes()).hexdigest() for rel in PROTECTED_SHA256}
        assert observed == PROTECTED_SHA256
        assert GATE.read_text(encoding="utf-8").splitlines()[20] == EVIDENCE_ROW
        assert "E-68" not in GATE.read_text(encoding="utf-8") and "errata" not in GATE.read_text(encoding="utf-8")


CLOSURE = ROOT / "docs" / "decisions" / "program_closure.md"
AUDIT = ROOT / "docs" / "QUALITY_AUDIT.md"
#: the closing record up to the E-68 block, as E-67 left it (the E-67 block is its last), with the blank line between
CLOSURE_BEFORE_E68_SHA256 = "b118560382138871c90f2da1b69e1e59d936610b9208446fc1b4903eba44d15d"


class TestTheClosingRecordAndTheAudit:
    """The dated E-68 block of docs/decisions/program_closure.md §9, and D4 and item 10 of the quality audit."""

    def test_the_e68_block_is_appended_and_nothing_above_it_changed(self) -> None:
        raw = CLOSURE.read_text(encoding="utf-8")
        marker = "**E-68 (2026-11-11).**"
        assert raw.count(marker) == 1 and raw.index("**E-67 (2026-11-11).**") < raw.index(marker)
        assert hashlib.sha256(raw[: raw.index(marker)].encode("utf-8")).hexdigest() == CLOSURE_BEFORE_E68_SHA256
        # Moved at E-69: this pinned that the E-68 block was the record's last. The E-69 block is appended after it
        # (pinned in tests/test_unlock_needs_the_familys_record.py), so the E-68 block now ends, as it ended, just
        # before that one.
        after = raw.index("**E-69 (2026-11-11).**")
        assert raw[:after].rstrip().endswith("a fresh registry counts 88 / 275."), "the block ends where it ended"
        block = " ".join(raw[raw.index(marker) :].split())
        for phrase in (
            "H1's gate record has an erratum for three image links of its evidence; nothing in the record or its "
            "evidence is edited.",
            "**What was wrong, and since when.** Since the gate's commit `08db87f` (2026-10-17)",
            "`s4-base-buy_hold-1x.md` line 75, `s4-base-donchian_20_55-1x.md` line 76 and "
            "`s4-base-tsm_12_1_long_short-1x.md` line 75",
            "No commit in the history ever held the three",
            "**Who found it.** The quality audit of 2026-11-10, finding D4 of `docs/QUALITY_AUDIT.md` (remaining work "
            "item 10)",
            'the owner said **«کار های باقی مانده را انجام بده تا تمام شود»** ("do the remaining tasks until it is '
            'finished")',
            "relayed by the orchestrator session",
            "`docs/decisions/gate_c_errata.md`, entry G1, in the form of `gate_c_h3_errata.md`",
            "every number of the three is in their markdown",
            "a rerun of H1 on validation is refused since E-60 and would be three new validation-reading trials",
            "**The effect.** None on the decision or on any number",
            "on 37 validation-reading trials of H1 at the gate",
            "E-67's \"the block is the record's last\" in `tests/test_cli_bad_data.py`",
            "**Nothing above this block changes.**",
            "the test split stays locked",
        ):
            assert phrase in block, phrase
        assert "`161868f`" in block and "`08db87f`" in block

    def test_the_record_above_the_block_is_mains(self) -> None:
        """The prefix is the record as E-67 left it, byte for byte, plus the one blank line before the block."""
        raw = CLOSURE.read_text(encoding="utf-8")
        before = raw[: raw.index("**E-68 (2026-11-11).**")]
        assert before.endswith("a fresh registry counts 88 / 275.\n\n")
        assert hashlib.sha256(before[:-1].encode("utf-8")).hexdigest() == (
            "d72e9fd3c215af139f126adab1c7d5470721bb7bd5dce0b27ec0abd0cdcc3f86"
        ), "the record of main 0b03fe9"

    def test_the_moved_pin_carries_its_reason(self) -> None:
        moved = (ROOT / "tests" / "test_cli_bad_data.py").read_text(encoding="utf-8")
        assert "Moved at E-68: this pinned that the E-67 block was the record's last." in moved

    def test_the_audit_marks_d4_and_item_10_done(self) -> None:
        text = AUDIT.read_text(encoding="utf-8")
        (d4,) = [line for line in text.splitlines() if line.startswith("| D4 |")]
        assert "**recorded** in E-68 (2026-11-11): erratum G1 of `docs/decisions/gate_c_errata.md`" in d4
        assert "remaining (5, item 10)" not in d4
        flat = " ".join(text.split())
        assert (
            "10. **Done in E-68 (2026-11-11):** the erratum is written, `docs/decisions/gate_c_errata.md` (G1)" in flat
        )
        assert "The item read: **D4: the three missing tear-sheet PNGs** are in protected evidence files." in flat
