"""E-54: the H5 configuration files against H3's and H4's (docs/decisions/h5_proposal.md §3): the risk envelope differs
in exactly the two USD caps, the execution model in the research scale alone, the strategy YAMLs copy their common
blocks from ``rank_momentum.yaml``; the hashes are pinned (a change here is a new configuration)."""

from __future__ import annotations

import dataclasses
from decimal import Decimal
from pathlib import Path

import pytest
import yaml

from cts.config.loader import RiskLimits, load_risk_limits
from cts.execution.sim import SimConfig
from cts.strategies.catalog import build_portfolio_strategy, load_strategy
from cts.strategies.portfolio import is_hedged_book
from cts.strategies.tsm import TSM_STRATEGY_CLASSES
from tests.test_momentum_strategies import _plain

D = Decimal
ROOT = Path(__file__).resolve().parent.parent
H3_RISK = ROOT / "config" / "risk" / "h3.yaml"
H5_RISK = ROOT / "config" / "risk" / "h5.yaml"
H3_EXECUTION = ROOT / "config" / "execution" / "h3_research.yaml"
H5_EXECUTION = ROOT / "config" / "execution" / "h5_research.yaml"
#: The canonical-JSON SHA-256 of each file: changing a value is a new configuration.
STRATEGY_HASHES = {
    "tsm_vol_scaled": "8e14c19853ad3399c8a056209c65de4841946eb75ade4d56370838ecf93a4e18",
    "tsm_vol_scaled_banded": "01a8e89279eb49ec5cfc5bc8b072ce10de3204c1ae824273b2bfc513197c375a",
    "naive_tsm": "27dffe2635792a659f0a022de67f21100f8de48b849c9c6a775b4fd047dce926",
}
H5_RISK_HASH = "e6e5d76fb9dcb1fee27bdc86e9cd91a6706f2bb73fac42ccd8eb4f2f7543efd1"
H5_EXECUTION_HASH = "5b6f0a1dd382a6cfa985b3942c872cec14cb804313420f87d994bdf6770f862c"


class TestRiskEnvelope:
    def test_h5_differs_from_h3_in_exactly_the_two_usd_caps(self) -> None:
        h3, h5 = load_risk_limits(H3_RISK), load_risk_limits(H5_RISK)
        differ = {
            f.name
            for f in dataclasses.fields(RiskLimits)
            if f.name not in ("config_hash", "source") and getattr(h3, f.name) != getattr(h5, f.name)
        }
        assert differ == {"max_position_notional_usd", "max_order_notional_usd"}
        assert h5.max_position_notional_usd == h5.max_order_notional_usd == D(15_000)
        assert h3.max_position_notional_usd == h3.max_order_notional_usd == D(1_500), "H3's file is untouched"

    def test_the_raw_files_agree_key_by_key(self) -> None:
        h3 = yaml.safe_load(H3_RISK.read_text(encoding="utf-8"))["limits"]
        h5 = yaml.safe_load(H5_RISK.read_text(encoding="utf-8"))["limits"]
        assert list(h3) == list(h5), "the same keys in the same order"
        assert {k for k in h3 if h3[k] != h5[k]} == {"max_position_notional_usd", "max_order_notional_usd"}

    def test_the_caps_are_the_same_fractions_of_the_scale_as_h3s(self) -> None:
        h3, h5 = load_risk_limits(H3_RISK), load_risk_limits(H5_RISK)
        h3_scale = SimConfig.from_yaml(H3_EXECUTION).initial_equity_usd
        h5_scale = SimConfig.from_yaml(H5_EXECUTION).initial_equity_usd
        assert h5.max_position_notional_usd / h5_scale == h3.max_position_notional_usd / h3_scale == D("0.15")
        assert h5.per_asset_fraction_of_equity == D("0.15")

    def test_the_header_says_the_two_hedged_limits_are_not_applied_and_why(self) -> None:
        text = H5_RISK.read_text(encoding="utf-8")
        assert "docs/decisions/h5_proposal.md" in text and "hedged_book = False" in text and "E-45" in text
        assert "docs/HYPOTHESIS_H3.md §7 (DRAFT" not in text, "the header was rewritten for H5"

    def test_the_hash_is_pinned(self) -> None:
        assert load_risk_limits(H5_RISK).config_hash == H5_RISK_HASH


class TestExecutionModel:
    def test_h5_differs_from_h3_in_the_research_scale_alone(self) -> None:
        h3, h5 = SimConfig.from_yaml(H3_EXECUTION).as_dict(), SimConfig.from_yaml(H5_EXECUTION).as_dict()
        assert {k for k in h3 if h3[k] != h5[k]} == {"initial_equity_usd"}
        assert (h3["initial_equity_usd"], h5["initial_equity_usd"]) == ("10000", "100000")

    def test_the_header_explains_the_scale(self) -> None:
        text = H5_EXECUTION.read_text(encoding="utf-8")
        assert "docs/decisions/h5_proposal.md §1 item 5, §3" in text and "196 USD per name" in text
        assert "NOT a capital allocation" in text

    def test_the_hash_is_pinned(self) -> None:
        assert SimConfig.from_yaml(H5_EXECUTION).config_hash == H5_EXECUTION_HASH


class TestStrategyYamls:
    @pytest.mark.parametrize("name", sorted(STRATEGY_HASHES))
    def test_the_file_loads_and_builds_the_catalog_class(self, name: str) -> None:
        cfg = load_strategy(name)
        strategy = build_portfolio_strategy(cfg)
        assert isinstance(strategy, TSM_STRATEGY_CLASSES[name]) and strategy.strategy_id == f"{name}/default"
        assert not is_hedged_book(strategy), "a directional book: E-45's hedged-book limits do not apply"

    @pytest.mark.parametrize("name", sorted(STRATEGY_HASHES))
    def test_the_common_blocks_are_rank_momentums_verbatim(self, name: str) -> None:
        params, h4 = _plain(load_strategy(name).params), _plain(load_strategy("rank_momentum").params)
        assert isinstance(params, dict) and isinstance(h4, dict)
        for key in ("interval", "decision_hour_utc", "universe", "sizing", "signal"):
            assert params[key] == h4[key], f"{name}: the {key} block is H4's, verbatim"
        assert params["signal"] == {"lookback_days": 21, "skip_days": 1}, "the proposal's 21-1 signal"
        assert params["sizing"]["min_notional_default_usd"] == 5
        assert "legs" not in params

    def test_the_family_blocks(self) -> None:
        volatility = {"lookback_days": 30, "annualisation_days": 365}
        h5a = _plain(load_strategy("tsm_vol_scaled").params)
        h5b = _plain(load_strategy("tsm_vol_scaled_banded").params)
        twin = _plain(load_strategy("naive_tsm").params)
        assert isinstance(h5a, dict) and isinstance(h5b, dict) and isinstance(twin, dict)
        assert h5a["volatility"] == h5b["volatility"] == volatility
        assert h5b["band"] == {"z": 0.5} and "band" not in h5a
        assert "volatility" not in twin and "band" not in twin, "the twin has no per-name volatility scaling"
        assert twin == _plain(load_strategy("naive_momentum").params), "the twin's parameters are naive_momentum's"

    @pytest.mark.parametrize("name", sorted(STRATEGY_HASHES))
    def test_the_header_and_the_hash(self, name: str) -> None:
        text = (ROOT / "config" / "strategies" / f"{name}.yaml").read_text(encoding="utf-8")
        assert "docs/decisions/h5_proposal.md" in text and "§3" in text and "tuned on data" in text
        assert load_strategy(name).config_hash == STRATEGY_HASHES[name]
