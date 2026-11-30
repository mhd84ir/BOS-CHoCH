"""E-76: family H7's runner spec for the development grid only (``cts/research/campaign_h7.py``): the fifteen points of
``docs/decisions/h6_proposal.md`` §3.2 with the primary at the centre, the requests and their configurations as the
campaign runner builds a grid point's, the train-only window, what the spec refuses, and that E6's plateau reads the
two-axis grid. Nothing here runs a trial."""

from __future__ import annotations

import dataclasses
from decimal import Decimal
from pathlib import Path

import pytest

from cts.backtest.splits import Splits
from cts.core.time import parse_utc
from cts.research.campaign_h3 import FAMILY_SPECS, H3RunRequest, request_strategy_config
from cts.research.campaign_h7 import (
    H7_DEV_SPEC,
    H7_DEVELOPMENT_WINDOW_UTC,
    H7_GRID_LOOKBACK_DAYS,
    H7_GRID_TOP_N,
    H7_LEG_QUANTILE_PCT,
    H7_PRIMARY,
    H7_TWIN,
    H7A,
    DevGridSpec,
)
from cts.research.experiments import ExperimentError, plateau
from cts.strategies.catalog import build_portfolio_strategy, load_strategy
from cts.strategies.lowvol import LowVolBetaBalancedStrategy

ROOT = Path(__file__).resolve().parent.parent
SPLITS = Splits.load(ROOT / "config" / "splits.json")


class TestTheGrid:
    def test_fifteen_points_with_the_primary_at_the_centre(self) -> None:
        points = H7_DEV_SPEC.points()
        assert len(points) == 15 == len(set(points))
        assert H7_GRID_LOOKBACK_DAYS == (15, 21, 30, 42, 60) and H7_GRID_TOP_N == (24, 30, 36)
        assert H7_PRIMARY == (30, 30) and H7_LEG_QUANTILE_PCT == 20
        assert H7_DEV_SPEC.centre == (30, 30, 20) and points[7] == H7_DEV_SPEC.centre, "the middle of 15"
        assert H7_GRID_LOOKBACK_DAYS[2] == 30 and H7_GRID_TOP_N[1] == 30, "the centre of each axis"
        assert points == tuple((lb, n, 20) for lb in H7_GRID_LOOKBACK_DAYS for n in H7_GRID_TOP_N)
        assert {p[2] for p in points} == {20}, "the leg quantile is fixed: a single third coordinate"

    def test_the_spec_is_h7a_under_h7_dev_and_nothing_else(self) -> None:
        assert H7_DEV_SPEC.family == "H7" and H7_DEV_SPEC.hypothesis_id == "H7-dev"
        assert H7_DEV_SPEC.strategy == H7A == "lowvol_beta_balanced" and H7_TWIN == "naive_lowvol"
        assert H7_DEV_SPEC.variant_label == "H7a" and H7_DEV_SPEC.trial_prefix == "h7dev"
        assert "H7" not in FAMILY_SPECS, "not the §9 campaign's plan: H7 decides on forward readings, not here"

    def test_the_requests(self) -> None:
        reqs = H7_DEV_SPEC.requests()
        assert [r.label for r in reqs] == [f"grid-h7a-l{lb}n{n}" for lb, n, _ in H7_DEV_SPEC.points()]
        assert len({r.label for r in reqs}) == 15
        for req, (lookback, top_n, _) in zip(reqs, H7_DEV_SPEC.points(), strict=True):
            assert req == H3RunRequest(
                req.label,
                "lowvol_beta_balanced",
                1.0,
                "plateau",
                {"volatility": {"lookback_days": lookback}, "universe": {"top_n": top_n}},
            )
            assert H7_DEV_SPEC.trial_id(req) == f"h7dev-{req.label}"
        assert H7_DEV_SPEC.request(H7_DEV_SPEC.centre).label == "grid-h7a-l30n30"

    def test_each_point_moves_the_two_keys_and_nothing_else(self) -> None:
        base = load_strategy(H7A)
        for req in H7_DEV_SPEC.requests():
            cfg = H7_DEV_SPEC.strategy_config(req)
            assert cfg == request_strategy_config(req), "built as the campaign runner builds a grid point"
            lookback = req.param_overrides["volatility"]["lookback_days"]  # type: ignore[index]
            top_n = req.param_overrides["universe"]["top_n"]  # type: ignore[index]
            assert cfg.params["volatility"] == {**base.params["volatility"], "lookback_days": lookback}
            assert cfg.params["universe"] == {**base.params["universe"], "top_n": top_n}
            for key in ("legs", "beta", "sizing", "interval", "decision_hour_utc"):
                assert cfg.params[key] == base.params[key], f"{key} is fixed by the grid"
            strategy = build_portfolio_strategy(cfg)
            assert isinstance(strategy, LowVolBetaBalancedStrategy)
            assert strategy.volatility.lookback_days == lookback and strategy.beta.lookback_days == 30
            assert strategy.universe is not None and strategy.universe.params.top_n == top_n
            assert strategy.entry_quantile == strategy.exit_quantile == Decimal("0.2")

    def test_the_centre_is_the_committed_configuration(self) -> None:
        centre = H7_DEV_SPEC.strategy_config(H7_DEV_SPEC.request(H7_DEV_SPEC.centre))
        assert centre.config_hash == load_strategy(H7A).config_hash
        others = {H7_DEV_SPEC.strategy_config(r).config_hash for r in H7_DEV_SPEC.requests()}
        assert len(others) == 15

    def test_a_point_off_the_grid_is_refused(self) -> None:
        for point in ((30, 30, 40), (28, 30, 20), (30, 40, 20)):
            with pytest.raises(ExperimentError, match="is not a point"):
                H7_DEV_SPEC.request(point)

    def test_e6s_plateau_reads_the_two_axis_grid(self) -> None:
        """``plateau`` steps along three axes; the fixed third coordinate has no neighbour, so a flat surface has no
        cliff, and a drop between neighbours on either moving axis is one."""
        flat = plateau({p: 1.0 for p in H7_DEV_SPEC.points()}, 0.3)
        assert flat.score == 1.0 and flat.max_adjacent_drop == 0.0 and not flat.cliffs
        lookback_cliff = {p: (0.5 if p[0] == 60 else 1.0) for p in H7_DEV_SPEC.points()}
        res = plateau(lookback_cliff, 0.3)
        assert len(res.cliffs) == 3 and all({a[0], b[0]} == {42, 60} for a, b, _ in res.cliffs)
        top_n_cliff = {p: (0.5 if p[1] == 36 else 1.0) for p in H7_DEV_SPEC.points()}
        assert len(plateau(top_n_cliff, 0.3).cliffs) == 5


class TestTheWindow:
    def test_the_development_window_is_the_proposals_and_lies_in_the_train_split(self) -> None:
        assert H7_DEVELOPMENT_WINDOW_UTC == ("2020-08-01T00:00:00.000Z", "2024-01-31T23:59:59.999Z")
        start, end = H7_DEV_SPEC.development_window_ms()
        assert SPLITS.overlapping(start, end) == ("train",)
        assert end == SPLITS.train.end_ms, "it ends at the train split's last millisecond"
        H7_DEV_SPEC.check_window(SPLITS, start, end)

    @pytest.mark.parametrize(
        ("start", "end", "touches"),
        [
            ("2023-06-01", "2024-02-01T00:00:00.000Z", "train, validation"),
            ("2024-02-01", "2024-06-01", "validation"),
            ("2025-06-01", "2025-07-01", "test"),
            ("2026-10-16", "2026-11-01", "no split"),
        ],
    )
    def test_a_window_outside_the_train_split_is_refused(self, start: str, end: str, touches: str) -> None:
        with pytest.raises(ExperimentError, match=f"on the train split only; the window touches {touches}"):
            H7_DEV_SPEC.check_window(SPLITS, parse_utc(start), parse_utc(end))

    def test_an_empty_window_is_refused(self) -> None:
        start, _ = H7_DEV_SPEC.development_window_ms()
        with pytest.raises(ExperimentError, match="must end after it starts"):
            H7_DEV_SPEC.check_window(SPLITS, start, start)

    def test_a_window_that_begins_before_the_train_split_is_refused(self) -> None:
        """E-78: ``DevGridSpec.check_window`` (E-76) admitted a window that begins in no split before the train split
        and ends inside it, because ``Splits.overlapping`` names only the train split for it; it refuses it now, and
        every window it refused before keeps its words (the cases above)."""
        start, end = parse_utc("2020-01-15T00:00:00.000Z"), parse_utc("2020-03-01T23:59:59.999Z")
        assert SPLITS.overlapping(start, end) == ("train",)
        with pytest.raises(ExperimentError, match="2020-01-15T00:00:00.000Z is before its start 2020-02-01"):
            H7_DEV_SPEC.check_window(SPLITS, start, end)
        H7_DEV_SPEC.check_window(SPLITS, SPLITS.train.start_ms, end)  # from the train split's first millisecond


class TestTheSpecRefuses:
    @pytest.mark.parametrize(
        ("changes", "says"),
        [
            ({"hypothesis_id": "H7"}, "runs under H7-dev, not 'H7'"),
            ({"primary": (21, 30)}, "lookback_days 21 is not the centre"),
            ({"primary": (30, 24)}, "top_n 24 is not the centre"),
            ({"top_n": (24, 30)}, "top_n 30 is not the centre"),
            ({"lookback_days": (15, 30, 21, 42, 60)}, "strictly increasing"),
            ({"development_window_utc": ("2024-01-31", "2020-08-01")}, "must end after it starts"),
        ],
    )
    def test_a_spec_that_is_not_centred_or_not_dev(self, changes: dict[str, object], says: str) -> None:
        with pytest.raises(ExperimentError, match=says):
            dataclasses.replace(H7_DEV_SPEC, **changes)  # type: ignore[arg-type]

    def test_the_spec_is_frozen(self) -> None:
        with pytest.raises(dataclasses.FrozenInstanceError):
            H7_DEV_SPEC.strategy = "naive_lowvol"  # type: ignore[misc]
        assert isinstance(H7_DEV_SPEC, DevGridSpec)
