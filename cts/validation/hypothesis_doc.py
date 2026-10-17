"""Read the machine-readable copy of the pre-registration (docs/HYPOTHESIS.md §8.1).

The frozen hypothesis document carries, under the heading ``8.1``, a fenced ``yaml`` block
with every pre-registered quantity (thresholds, kill levels, grid, costs, trial budget, regime
definitions). This module extracts and parses that block; nothing here ever writes to the
document. The trial registry (E-18) reads the trial ceiling from it, the acceptance gate (E-20)
the thresholds, the experiment runner (E-21) the grid and the cost multipliers, and a test
asserts that the parsed thresholds equal the gate's own constants.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Final

import yaml

from cts.backtest.splits import DEFAULT_HYPOTHESIS_PATH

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
    unit_notional_usd: int
    initial_equity_usd: int
    costs: Mapping[str, object]
    annualization_periods: int
    thresholds: Mapping[str, object]
    kill_levels: Mapping[str, object]
    regime: Mapping[str, object]
    trial_budget: Mapping[str, object]
    test_split_rule: str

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
            unit_notional_usd=_int(data, "unit_notional_usd"),
            initial_equity_usd=_int(data, "initial_equity_usd"),
            costs=_mapping(data, "costs"),
            annualization_periods=_int(data, "annualization_periods"),
            thresholds=_mapping(data, "thresholds"),
            kill_levels=_mapping(data, "kill_levels"),
            regime=_mapping(data, "regime"),
            trial_budget=_mapping(data, "trial_budget"),
            test_split_rule=_str(data, "test_split_rule"),
        )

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

    def grid_points(self) -> tuple[tuple[int, int, int], ...]:
        """The Cartesian product ``left_bars × right_bars × min_bars`` in document order (27 points)."""
        return tuple(
            (left, right, min_bars)
            for left in self.grid["left_bars"]
            for right in self.grid["right_bars"]
            for min_bars in self.grid["min_bars"]
        )


def load_preregistered(path: str | Path = DEFAULT_HYPOTHESIS_PATH) -> Preregistered:
    p = Path(path)
    try:
        text = p.read_text(encoding="utf-8")
    except OSError as exc:
        raise HypothesisDocumentError(f"cannot read {p}: {exc}") from exc
    return Preregistered.from_mapping(extract_preregistered_yaml(text))


def trial_ceiling_for(hypothesis_id: str, path: str | Path = DEFAULT_HYPOTHESIS_PATH) -> int | None:
    """The pre-registered ceiling of ``hypothesis_id``, or ``None`` when the document does not govern it."""
    try:
        pre = load_preregistered(path)
    except HypothesisDocumentError:
        return None
    return pre.trial_ceiling if pre.hypothesis_family == hypothesis_id else None


__all__ = [
    "HypothesisDocumentError",
    "Preregistered",
    "extract_preregistered_yaml",
    "load_preregistered",
    "trial_ceiling_for",
]
