"""Read the machine-readable copy of a pre-registration (docs/HYPOTHESIS.md §8.1; docs/HYPOTHESIS_<family>.md §8.1).

A hypothesis document carries, under the heading ``8.1``, a fenced ``yaml`` block with every
pre-registered quantity (thresholds, kill levels, grid, costs, trial budget, regime definitions).
This module extracts and parses that block; nothing here ever writes to the document. The trial
registry (E-18) reads the trial ceiling from it, the acceptance gate (E-20) the thresholds, the
experiment runner (E-21) the grid and the cost multipliers, and a test asserts that the parsed H1
thresholds equal the gate's own constants.

Family-aware since E-47: :func:`trial_ceiling_for` resolves the governing document from the
hypothesis id (:mod:`cts.validation.families`) when no path is given, and a block without a fixed
``unit_notional_usd`` (a portfolio family sized by a volatility target) parses with ``None`` there.
What the parser returns for the H1 document is unchanged.

Since E-62 the parser's acceptance is a condition of the family guards, not only of the ceiling:
:func:`preregistration_refusal` says why a document is not the frozen pre-registration of a family, and this module
hands it to :mod:`cts.backtest.splits` when it is imported (``install_preregistration_check``), because that module
reads text only and sits below this one. A validation-reading trial is registered, and the test split is unlocked,
only under a document this function accepts.

Since E-75 a §8.1 block may declare a ``forward_window`` (:class:`ForwardWindow`, :func:`forward_window_of`): the one
span after the test split's end that a frozen document's trials may read, which the harnesses admit and rule R1 counts
(``cts.backtest.splits.require_before_forward``). A block without the key parses exactly as before; a block whose
declaration breaks the rule does not parse at all, so it governs nothing (fail closed). The reading is handed down to
``cts.backtest.splits`` with the check (``install_forward_window_reader``).
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Final

import yaml

from cts.backtest.splits import (
    DEFAULT_HYPOTHESIS_PATH,
    STATUS_WITHDRAWN,
    document_status,
    forward_boundary_ms,
    install_forward_window_reader,
    install_preregistration_check,
)
from cts.core.time import MS_PER_DAY, format_utc, parse_utc
from cts.validation.families import family_of, hypothesis_document_for

_SECTION_RE: Final[re.Pattern[str]] = re.compile(r"^###\s+8\.1\b.*$", re.MULTILINE)
_FENCE_RE: Final[re.Pattern[str]] = re.compile(r"```yaml\s*\n(.*?)\n```", re.DOTALL)


class HypothesisDocumentError(ValueError):
    """The hypothesis document has no parseable §8.1 block, or the block lacks a required key."""


def extract_preregistered_yaml(text: str) -> Mapping[str, object]:
    """The first fenced ``yaml`` block after the ``### 8.1`` heading, parsed with ``yaml.safe_load``."""
    heading = _SECTION_RE.search(text)
    if heading is None:
        raise HypothesisDocumentError("no '### 8.1' heading in the hypothesis document")
    fence = _FENCE_RE.search(text, heading.end())
    if fence is None:
        raise HypothesisDocumentError("no fenced yaml block after the 8.1 heading")
    try:
        data = yaml.safe_load(fence.group(1))
    except yaml.YAMLError as exc:
        raise HypothesisDocumentError(f"invalid yaml in the 8.1 block: {exc}") from exc
    if not isinstance(data, dict) or not all(isinstance(k, str) for k in data):
        raise HypothesisDocumentError("the 8.1 block must be a mapping with string keys")
    return data


def _mapping(data: Mapping[str, object], key: str) -> Mapping[str, object]:
    value = data.get(key)
    if not isinstance(value, Mapping):
        raise HypothesisDocumentError(f"8.1 block: {key!r} must be a mapping")
    return {str(k): v for k, v in value.items()}


def _int(data: Mapping[str, object], key: str) -> int:
    value = data.get(key)
    if isinstance(value, bool) or not isinstance(value, int):
        raise HypothesisDocumentError(f"8.1 block: {key!r} must be an integer")
    return value


def _str(data: Mapping[str, object], key: str) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value:
        raise HypothesisDocumentError(f"8.1 block: {key!r} must be a non-empty string")
    return value


def _optional_int(data: Mapping[str, object], key: str) -> int | None:
    if key not in data or data[key] is None:
        return None
    return _int(data, key)


#: ``registered_utc`` values that mean "not frozen" (docs/HYPOTHESIS_H2.md, docs/HYPOTHESIS_H3.md drafts).
DRAFT_MARKERS: Final[tuple[str, ...]] = ("", "DRAFT", "draft", "UNSET", "unset")


@dataclass(frozen=True, slots=True)
class ForwardWindow:
    """The §8.1 ``forward_window`` of a document (E-75): ``[start_ms, end_ms]``, end-inclusive, after the test split.

    Written in the block as two quoted timestamps in the form ``format_utc`` writes::

        forward_window:
          start: "2027-02-01T00:00:00.000Z"
          end: "2030-01-31T23:59:59.999Z"

    The rule (:func:`_forward_window`): exactly the keys ``start`` and ``end``; ``start`` a 00:00 UTC strictly after
    the test split's end (read from ``config/splits.json`` at each parse); ``end`` the last millisecond of a UTC day,
    after ``start``; and, once the document is frozen, ``start`` not before its ``registered_utc``, so that nothing
    the window holds can have been seen when the configuration was frozen. A draft may declare one; it admits nothing
    until it is frozen and parses.
    """

    start_ms: int
    end_ms: int


def _utc_text(value: object, key: str) -> int:
    """A quoted timestamp in ``format_utc``'s form (``2027-02-01T00:00:00.000Z``), else an error: no other spelling."""
    if not isinstance(value, str):
        raise HypothesisDocumentError(
            f"8.1 block: {key!r} must be a quoted UTC timestamp written as YYYY-MM-DDTHH:MM:SS.sssZ, not {value!r}"
        )
    try:
        ms = parse_utc(value)
    except ValueError as exc:
        raise HypothesisDocumentError(f"8.1 block: {key!r} is not a UTC timestamp: {value!r}") from exc
    if format_utc(ms) != value:
        raise HypothesisDocumentError(
            f"8.1 block: {key!r} must be written as YYYY-MM-DDTHH:MM:SS.sssZ ({format_utc(ms)!r}), not {value!r}"
        )
    return ms


def _forward_window(data: Mapping[str, object]) -> ForwardWindow | None:
    """The block's ``forward_window`` by the rule of :class:`ForwardWindow`; ``None`` when the key is absent (E-75).

    Any declaration that breaks the rule raises :class:`HypothesisDocumentError`, so the whole block does not parse:
    a document whose forward window cannot be read governs nothing, and a key that is present is never ignored.
    """
    if "forward_window" not in data:
        return None
    value = data["forward_window"]
    if not isinstance(value, Mapping) or set(value) != {"start", "end"}:
        raise HypothesisDocumentError("8.1 block: 'forward_window' must be a mapping of exactly 'start' and 'end'")
    start_ms = _utc_text(value["start"], "forward_window.start")
    end_ms = _utc_text(value["end"], "forward_window.end")
    boundary = forward_boundary_ms()
    if start_ms % MS_PER_DAY != 0:
        raise HypothesisDocumentError("8.1 block: 'forward_window.start' must be 00:00:00.000 UTC")
    if start_ms <= boundary:
        raise HypothesisDocumentError(
            f"8.1 block: 'forward_window.start' {format_utc(start_ms)} must be after the test split's end "
            f"({format_utc(boundary)}, config/splits.json)"
        )
    if (end_ms + 1) % MS_PER_DAY != 0 or end_ms <= start_ms:
        raise HypothesisDocumentError(
            "8.1 block: 'forward_window.end' must be the last millisecond of a UTC day (23:59:59.999Z) after its start"
        )
    registered = data.get("registered_utc")
    if registered is not None and str(registered).strip() not in DRAFT_MARKERS:
        try:
            frozen_ms = parse_utc(str(registered))
        except ValueError as exc:
            raise HypothesisDocumentError(
                f"8.1 block: 'registered_utc' {registered!r} is not a UTC timestamp, so the forward window cannot be "
                "checked against the freeze"
            ) from exc
        if start_ms < frozen_ms:
            raise HypothesisDocumentError(
                f"8.1 block: 'forward_window.start' {format_utc(start_ms)} is before the freeze ('registered_utc' "
                f"{registered!r}): a forward window starts on or after its document's freeze"
            )
    return ForwardWindow(start_ms, end_ms)


@dataclass(frozen=True, slots=True)
class Preregistered:
    """Typed view of the §8.1 block; ``raw`` keeps the full mapping."""

    raw: Mapping[str, object]
    hypothesis_family: str
    instrument: str
    decision_split: str
    decision_timeframe: str
    alternative_timeframes: tuple[str, ...]
    primary_params: Mapping[str, object]
    grid: Mapping[str, tuple[int, ...]]
    unit_notional_usd: int | None
    initial_equity_usd: int
    costs: Mapping[str, object]
    annualization_periods: int
    thresholds: Mapping[str, object]
    kill_levels: Mapping[str, object]
    regime: Mapping[str, object]
    trial_budget: Mapping[str, object]
    test_split_rule: str
    registered_utc: str | None = None
    #: E-75: the declared forward window, ``None`` for a block without the key (every document before H7's freeze)
    forward_window: ForwardWindow | None = None

    @classmethod
    def from_mapping(cls, data: Mapping[str, object]) -> Preregistered:
        grid_raw = _mapping(data, "grid")
        grid: dict[str, tuple[int, ...]] = {}
        for key, values in grid_raw.items():
            if not isinstance(values, list) or not all(isinstance(v, int) and not isinstance(v, bool) for v in values):
                raise HypothesisDocumentError(f"8.1 block: grid.{key} must be a list of integers")
            grid[key] = tuple(values)
        alternatives = data.get("alternative_timeframes", [])
        if not isinstance(alternatives, list) or not all(isinstance(a, str) for a in alternatives):
            raise HypothesisDocumentError("8.1 block: alternative_timeframes must be a list of strings")
        return cls(
            raw=data,
            hypothesis_family=_str(data, "hypothesis_family"),
            instrument=_str(data, "instrument"),
            decision_split=_str(data, "decision_split"),
            decision_timeframe=_str(data, "decision_timeframe"),
            alternative_timeframes=tuple(alternatives),
            primary_params=_mapping(data, "primary_params"),
            grid=grid,
            unit_notional_usd=_optional_int(data, "unit_notional_usd"),
            initial_equity_usd=_int(data, "initial_equity_usd"),
            costs=_mapping(data, "costs"),
            annualization_periods=_int(data, "annualization_periods"),
            thresholds=_mapping(data, "thresholds"),
            kill_levels=_mapping(data, "kill_levels"),
            regime=_mapping(data, "regime"),
            trial_budget=_mapping(data, "trial_budget"),
            test_split_rule=_str(data, "test_split_rule"),
            registered_utc=None if data.get("registered_utc") is None else str(data["registered_utc"]),
            forward_window=_forward_window(data),
        )

    @property
    def is_frozen(self) -> bool:
        """``registered_utc`` carries a date: the document is frozen (H1); a draft marker or no value means not."""
        return self.registered_utc is not None and self.registered_utc.strip() not in DRAFT_MARKERS

    @property
    def trial_ceiling(self) -> int:
        return _int(self.trial_budget, "ceiling")

    @property
    def planned_total(self) -> int:
        return _int(self.trial_budget, "planned_total")

    @property
    def cost_multipliers(self) -> tuple[float, ...]:
        raw = self.costs.get("multipliers")
        if not isinstance(raw, list) or not all(isinstance(m, int | float) and not isinstance(m, bool) for m in raw):
            raise HypothesisDocumentError("8.1 block: costs.multipliers must be a list of numbers")
        return tuple(float(m) for m in raw)

    # ---- the H3 blocks (task E-46; docs/HYPOTHESIS_H3.md §4, §8, §8.1) --------------------------------------

    @property
    def family_block(self) -> Mapping[str, object]:
        """The family's own block (``h3:`` for H3), empty for a document without one (H1)."""
        key = self.hypothesis_family.lower()
        value = self.raw.get(key)
        return {str(k): v for k, v in value.items()} if isinstance(value, Mapping) else {}

    @property
    def market_regime_symbol(self) -> str:
        """``regime.market_regime_symbol`` (``BTCUSDT`` for H3; the H1 document names no symbol: its instrument)."""
        value = self.regime.get("market_regime_symbol")
        return str(value) if isinstance(value, str) and value else "BTCUSDT"

    @property
    def funding_regime(self) -> Mapping[str, object] | None:
        """``regime.funding_regime`` (statistic, trailing days, minimum observations, labels) or ``None`` (H1)."""
        value = self.regime.get("funding_regime")
        return {str(k): v for k, v in value.items()} if isinstance(value, Mapping) else None

    @property
    def calendar_years(self) -> tuple[int, ...]:
        value = self.regime.get("calendar_years")
        if not isinstance(value, list) or not all(isinstance(y, int) and not isinstance(y, bool) for y in value):
            return ()
        return tuple(value)

    @property
    def t9(self) -> Mapping[str, object]:
        """The family's ``t9`` block (readings, block length, replications, seed); empty for H1."""
        value = self.family_block.get("t9")
        return {str(k): v for k, v in value.items()} if isinstance(value, Mapping) else {}

    @property
    def execution_flags(self) -> Mapping[str, object]:
        """The family's ``execution_flags`` block (``h3.execution_flags`` for H3), empty when the document has none.

        E-48 (docs/decisions/h3_freeze.md B6): ``exchange_step_sizes: true`` records that every decision-window H3
        run passes ``--exchange-step-sizes``; the campaign runner reads it from here so the document stays the source.
        """
        value = self.family_block.get("execution_flags")
        return {str(k): v for k, v in value.items()} if isinstance(value, Mapping) else {}

    @property
    def exchange_step_sizes_for_decision_window(self) -> bool:
        """``execution_flags.exchange_step_sizes`` as a boolean (``False`` when the document says nothing)."""
        return self.execution_flags.get("exchange_step_sizes") is True

    @property
    def decision_window(self) -> Mapping[str, str] | None:
        """``decision_window`` ``{start, end}`` as the harness writes ``notes.window_utc`` (rule R2); H1: ``None``."""
        value = self.raw.get("decision_window")
        if not isinstance(value, Mapping) or "start" not in value or "end" not in value:
            return None
        return {"start": str(value["start"]), "end": str(value["end"])}

    @property
    def burn_in_window(self) -> Mapping[str, str] | None:
        value = self.raw.get("burn_in_window")
        if not isinstance(value, Mapping) or "start" not in value or "end" not in value:
            return None
        return {"start": str(value["start"]), "end": str(value["end"])}

    def grid_points(self) -> tuple[tuple[int, ...], ...]:
        """The Cartesian product of the grid axes in document order.

        H1: ``left_bars × right_bars × min_bars`` (27 points); H3: ``lookback_days × universe_top_n ×
        leg_quantile_pct`` (18 points).
        """
        points: list[tuple[int, ...]] = [()]
        for values in self.grid.values():
            points = [(*p, v) for p in points for v in values]
        return tuple(points) if self.grid else ()


def load_preregistered(path: str | Path = DEFAULT_HYPOTHESIS_PATH) -> Preregistered:
    p = Path(path)
    try:
        text = p.read_text(encoding="utf-8")
    except OSError as exc:
        raise HypothesisDocumentError(f"cannot read {p}: {exc}") from exc
    return Preregistered.from_mapping(extract_preregistered_yaml(text))


def trial_ceiling_for(hypothesis_id: str, path: str | Path | None = None) -> int | None:
    """The pre-registered ceiling of ``hypothesis_id``, or ``None`` when no document governs it.

    ``path`` defaults to the family's governing document (``H1`` → ``docs/HYPOTHESIS.md``, ``H3`` and ``H3-dev`` →
    ``docs/HYPOTHESIS_H3.md``, :mod:`cts.validation.families`); a document whose ``hypothesis_family`` is not the
    id's family, or that is missing or unparseable, governs nothing (no ceiling). A draft document (not frozen)
    still carries its ceiling: the budget binds from the first run made under the family id. A closed document (E-57)
    keeps its ceiling too: it is the record of the budget the family left unused, and a ceiling only ever refuses.
    Since E-61 "no ceiling" no longer means "unbounded" for the trials the ceiling counts: a document that is
    missing, has no §8.1 block or declares another family admits no validation-reading trial at all
    (:func:`cts.backtest.splits.guard_family_may_register`). Since E-62 the same holds for a block that reads as
    frozen and does not parse (``None`` here), and for one whose ``trial_budget.ceiling`` is not an integer, which
    raises :class:`HypothesisDocumentError` here: the guard asks :func:`preregistration_refusal` first, so a
    validation read reaches this function only under a document that gives it an integer.
    """
    doc = Path(path) if path is not None else hypothesis_document_for(hypothesis_id)
    if document_status(doc) == STATUS_WITHDRAWN:
        return None  # a withdrawn family's document governs nothing (its trials are refused before registration)
    # not for a closed one: its trials are refused before registration too (splits.guard_family_may_register), and
    # dropping the ceiling as well would leave a register() made without that guard bounded by nothing
    try:
        pre = load_preregistered(doc)
    except HypothesisDocumentError:
        return None
    return pre.trial_ceiling if pre.hypothesis_family == family_of(hypothesis_id) else None


def preregistration_refusal(path: str | Path, family: str) -> str | None:
    """Why ``path`` is not the frozen pre-registration of ``family`` to this parser, or ``None`` when it is (E-62).

    The four things a guard that reads text cannot know (:mod:`cts.backtest.splits`): the §8.1 block **parses**
    (:func:`load_preregistered`: valid YAML, every required key with its type); it carries an integer
    ``trial_budget.ceiling``, the number the registry enforces; it is **frozen to the parser**
    (:attr:`Preregistered.is_frozen`); and it declares ``family`` **to the parser**. The last two differ from the
    text's reading when a key is written twice: the text reader takes the first ``registered_utc`` and the first
    ``hypothesis_family``, YAML the last. The answer is one clause, on one line, for the refusal that quotes it.
    Nothing else is judged: not the block's values, and not the document's hash, which is the test-split unlock's
    Stage 5 rule.
    """
    try:
        pre = load_preregistered(path)
        _ = pre.trial_ceiling
    except HypothesisDocumentError as exc:
        return " ".join(str(exc).split())
    if not pre.is_frozen:
        return f"8.1 block: 'registered_utc' is {pre.registered_utc!r} to the parser, a draft's"
    if pre.hypothesis_family != family:
        return f"8.1 block: 'hypothesis_family' is {pre.hypothesis_family!r} to the parser, not {family!r}"
    return None


def forward_window_of(path: str | Path) -> tuple[int, int] | None:
    """The ``forward_window`` that ``path``'s §8.1 block declares, as ``(start_ms, end_ms)``, or ``None`` (E-75).

    Raises :class:`HypothesisDocumentError` when the block does not parse, a broken declaration included. Whether the
    document may govern a forward read at all (frozen, undecided, the id's family) is
    ``cts.backtest.splits.governing_forward_window``'s question, which asks this one last.
    """
    window = load_preregistered(path).forward_window
    return None if window is None else (window.start_ms, window.end_ms)


# splits.py reads text and sits below this module: the parser's check is handed down, not imported there (E-62), and
# so is its reading of a forward window (E-75)
install_preregistration_check(preregistration_refusal)
install_forward_window_reader(forward_window_of)


__all__ = [
    "DRAFT_MARKERS",
    "ForwardWindow",
    "HypothesisDocumentError",
    "Preregistered",
    "extract_preregistered_yaml",
    "forward_window_of",
    "load_preregistered",
    "preregistration_refusal",
    "trial_ceiling_for",
]
