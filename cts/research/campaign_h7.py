"""Family H7's runner spec, for the development grid only (task E-76; docs/decisions/h7_proposal.md §4, §5.1 item 2).

The owner chose on 2026-11-25 to run E6 **before the freeze**, on a development window of the train split,
2020-08-01 → 2024-01-31 (``h7_proposal.md`` §4, "Fragility, before the freeze"): train-only, under the id ``H7-dev``,
not counted by rule R1, a kill only. :data:`H7_DEV_SPEC` is that grid: the fifteen points of
``docs/decisions/h6_proposal.md`` §3.2, ``volatility.lookback_days`` {15, 21, 30, 42, 60} × ``universe.top_n``
{24, 30, 36}, on H7a ``lowvol_beta_balanced``, with the primary (30, 30) at the centre. Each point is a
:class:`~cts.research.campaign_h3.H3RunRequest` (purpose ``plateau``, labels ``grid-h7a-l<lookback>n<top_n>``) whose
configuration is built as the campaign runner builds a grid point's
(:func:`~cts.research.campaign_h3.request_strategy_config`), so the centre's configuration hash is the committed YAML's.
:meth:`DevGridSpec.check_window` refuses, before anything is spent, a window that is not wholly inside the train split.
Nothing here runs a trial: a later task writes ``docs/HYPOTHESIS_H7.md`` and runs the grid on real data.

**Fixed, not moved by the grid** (``h6_proposal.md`` §3.2): the leg quantile 20 %, the basket estimator's 30 days, and
β's 30 returns and 20 pairs (``config/strategies/lowvol_beta_balanced.yaml``). The quantile is the grid key's third
coordinate, a single value, so that :func:`cts.research.experiments.plateau`, whose neighbours step along three axes,
reads the two-axis grid unchanged (a single value has no neighbour). The legs follow
:func:`cts.strategies.carry.leg_size`, which truncates: 4 + 4 names at ``top_n`` 24, 6 + 6 at 30 and 7 + 7 at 36 when
every universe name has a signal.

**What this is not.** It is not a :class:`~cts.research.campaign_h3.FamilySpec` and is not in ``FAMILY_SPECS``: that
runner plans §9's campaign on the validation split (decision runs, baselines, cost re-runs, the inverted run, the
gate), and family H7 decides on forward readings. The forward readings, R12, R24 and R36, the thresholds and E6's kill
levels, the count and the baselines' roles come with the document in a later task.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from cts.backtest.splits import Splits
from cts.config.loader import StrategyConfig
from cts.core.time import format_utc, parse_utc
from cts.research.campaign_h3 import H3RunRequest, request_strategy_config
from cts.research.experiments import ExperimentError

#: H7a, the primary and the only configuration taken forward (h7_proposal.md §4), and its twin for T6
H7A: Final[str] = "lowvol_beta_balanced"
H7_TWIN: Final[str] = "naive_lowvol"
#: h6_proposal.md §3.2's grid row, which h7_proposal.md §4 keeps
H7_GRID_LOOKBACK_DAYS: Final[tuple[int, ...]] = (15, 21, 30, 42, 60)
H7_GRID_TOP_N: Final[tuple[int, ...]] = (24, 30, 36)
H7_PRIMARY: Final[tuple[int, int]] = (30, 30)
#: the leg quantile in percent, fixed (the third coordinate of every grid key)
H7_LEG_QUANTILE_PCT: Final[int] = 20
#: h7_proposal.md §4: the development window of the train split, 3.5 years, ending at the train split's last millisecond
H7_DEVELOPMENT_WINDOW_UTC: Final[tuple[str, str]] = ("2020-08-01T00:00:00.000Z", "2024-01-31T23:59:59.999Z")


@dataclass(frozen=True, slots=True)
class DevGridSpec:
    """A family's development grid: train-only, under its ``-dev`` id, on one strategy, centred on the primary."""

    family: str
    hypothesis_id: str
    strategy: str
    #: the document's label of the strategy (``H7a``); the request labels use it in lower case
    variant_label: str
    lookback_days: tuple[int, ...]
    top_n: tuple[int, ...]
    primary: tuple[int, int]
    quantile_pct: int
    development_window_utc: tuple[str, str]
    #: the trial ids are ``<prefix>-<label>``
    trial_prefix: str

    def __post_init__(self) -> None:
        if self.hypothesis_id != f"{self.family}-dev":
            raise ExperimentError(f"a development grid runs under {self.family}-dev, not {self.hypothesis_id!r}")
        for name, axis, value in (
            ("lookback_days", self.lookback_days, self.primary[0]),
            ("top_n", self.top_n, self.primary[1]),
        ):
            if list(axis) != sorted(set(axis)):
                raise ExperimentError(f"the {name} axis must be strictly increasing: {axis}")
            if len(axis) % 2 == 0 or axis[len(axis) // 2] != value:
                raise ExperimentError(f"the primary's {name} {value} is not the centre of the axis {axis}")
        start, end = (parse_utc(t) for t in self.development_window_utc)
        if end <= start:
            raise ExperimentError("the development window must end after it starts")

    @property
    def centre(self) -> tuple[int, int, int]:
        """The primary's grid key: ``(lookback_days, top_n, quantile_pct)``."""
        return (*self.primary, self.quantile_pct)

    def points(self) -> tuple[tuple[int, int, int], ...]:
        """Every grid key, lookback outer and ``top_n`` inner (the order of a document's §8.1 grid)."""
        return tuple((lookback, top_n, self.quantile_pct) for lookback in self.lookback_days for top_n in self.top_n)

    def request(self, point: tuple[int, int, int]) -> H3RunRequest:
        """The run of one grid key: the strategy at 1× costs with the signal's lookback and the universe size moved."""
        lookback, top_n, quantile_pct = point
        if lookback not in self.lookback_days or top_n not in self.top_n or quantile_pct != self.quantile_pct:
            raise ExperimentError(f"{point} is not a point of the {self.family} development grid")
        return H3RunRequest(
            f"grid-{self.variant_label.lower()}-l{lookback}n{top_n}",
            self.strategy,
            1.0,
            "plateau",
            {"volatility": {"lookback_days": lookback}, "universe": {"top_n": top_n}},
        )

    def requests(self) -> list[H3RunRequest]:
        """The runs of :meth:`points`, in their order."""
        return [self.request(point) for point in self.points()]

    def strategy_config(self, req: H3RunRequest) -> StrategyConfig:
        """The configuration of a request, built as the campaign runner builds a grid point's."""
        return request_strategy_config(req)

    def trial_id(self, req: H3RunRequest) -> str:
        return req.trial_id(self.trial_prefix)

    def development_window_ms(self) -> tuple[int, int]:
        start, end = self.development_window_utc
        return parse_utc(start), parse_utc(end)

    def check_window(self, splits: Splits, start_ms: int, end_ms: int) -> None:
        """Refuse a window that is empty or not wholly inside the train split: the grid is train-only."""
        if end_ms <= start_ms:
            raise ExperimentError("the window must end after it starts")
        overlapping = splits.overlapping(start_ms, end_ms)
        if overlapping != ("train",):
            raise ExperimentError(
                f"the {self.family} development grid runs under {self.hypothesis_id} on the train split only; "
                f"the window touches {', '.join(overlapping) or 'no split'}"
            )
        # E-78: overlapping() asks for an intersection, so a window that begins before the train split's start (in no
        # split) touched the train split alone and was admitted; "wholly inside" is containment
        if start_ms < splits.train.start_ms:
            raise ExperimentError(
                f"the {self.family} development grid runs under {self.hypothesis_id} on the train split only; "
                f"{format_utc(start_ms)} is before its start {splits.train.start_utc}"
            )


H7_DEV_SPEC: Final[DevGridSpec] = DevGridSpec(
    family="H7",
    hypothesis_id="H7-dev",
    strategy=H7A,
    variant_label="H7a",
    lookback_days=H7_GRID_LOOKBACK_DAYS,
    top_n=H7_GRID_TOP_N,
    primary=H7_PRIMARY,
    quantile_pct=H7_LEG_QUANTILE_PCT,
    development_window_utc=H7_DEVELOPMENT_WINDOW_UTC,
    trial_prefix="h7dev",
)


__all__ = [
    "H7A",
    "H7_DEVELOPMENT_WINDOW_UTC",
    "H7_DEV_SPEC",
    "H7_GRID_LOOKBACK_DAYS",
    "H7_GRID_TOP_N",
    "H7_LEG_QUANTILE_PCT",
    "H7_PRIMARY",
    "H7_TWIN",
    "DevGridSpec",
]
