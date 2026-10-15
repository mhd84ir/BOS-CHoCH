"""YAML config → frozen dataclasses + config_hash (plan task E-08)."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from types import MappingProxyType

import pytest
from hypothesis import given
from hypothesis import strategies as st

from cts.config.loader import (
    RISK_LIMIT_KEYS,
    ConfigError,
    RiskLimits,
    StrategyConfig,
    canonical_json,
    config_hash,
    freeze,
    load_risk_limits,
    load_strategy_config,
    parse_yaml,
    thaw,
)

ROOT = Path(__file__).resolve().parent.parent

STRATEGY_A = """
strategy: bos_choch
variant: bos_entry_choch_exit
params:
  left_bars: 3
  right_bars: 3
  min_bars: 5
  max_swings: 200
"""

STRATEGY_A_REORDERED = """
# comments and ordering differ, values do not
params:
  max_swings: 200     # trailing comment
  min_bars:   5
  right_bars: 3
  left_bars:  3
variant: bos_entry_choch_exit
strategy: bos_choch
"""

STRATEGY_B = STRATEGY_A.replace("min_bars: 5", "min_bars: 7")


class TestHash:
    def test_stable_under_key_reordering_and_formatting(self) -> None:
        a = StrategyConfig.from_mapping(parse_yaml(STRATEGY_A))
        b = StrategyConfig.from_mapping(parse_yaml(STRATEGY_A_REORDERED))
        assert a.config_hash == b.config_hash
        assert len(a.config_hash) == 64
        assert a.params == b.params

    def test_changes_with_any_value(self) -> None:
        a = StrategyConfig.from_mapping(parse_yaml(STRATEGY_A))
        b = StrategyConfig.from_mapping(parse_yaml(STRATEGY_B))
        assert a.config_hash != b.config_hash

    @given(
        st.dictionaries(
            st.text(min_size=1, max_size=8),
            st.one_of(st.integers(), st.text(max_size=8), st.booleans(), st.lists(st.integers(), max_size=4)),
            max_size=8,
        )
    )
    def test_hash_is_permutation_invariant(self, data: dict[str, object]) -> None:
        items = list(data.items())
        shuffled = dict(reversed(items))
        assert config_hash(data) == config_hash(shuffled)
        assert canonical_json(data) == canonical_json(shuffled)

    def test_canonical_json_renders_decimals_and_frozen_views(self) -> None:
        frozen = freeze({"b": [1, 2], "a": {"x": Decimal("1.50")}})
        assert isinstance(frozen, MappingProxyType)
        assert canonical_json(frozen) == '{"a":{"x":"1.50"},"b":[1,2]}'
        assert thaw(frozen) == {"a": {"x": "1.50"}, "b": [1, 2]}


class TestStrategyConfig:
    def test_frozen_and_read_only_params(self) -> None:
        cfg = StrategyConfig.from_mapping(parse_yaml(STRATEGY_A))
        assert cfg.strategy_id == "bos_choch/bos_entry_choch_exit"
        with pytest.raises(AttributeError):
            cfg.variant = "leg_following"  # type: ignore[misc]
        with pytest.raises(TypeError):
            cfg.params["left_bars"] = 4  # type: ignore[index]

    def test_missing_keys_and_bad_shapes(self) -> None:
        with pytest.raises(ConfigError, match="strategy"):
            StrategyConfig.from_mapping(parse_yaml("variant: x\n"))
        with pytest.raises(ConfigError, match="params"):
            StrategyConfig.from_mapping(parse_yaml("strategy: a\nvariant: b\nparams: [1, 2]\n"))
        with pytest.raises(ConfigError, match="mapping"):
            parse_yaml("- just\n- a list\n")
        with pytest.raises(ConfigError, match="invalid YAML"):
            parse_yaml("a: [unclosed\n")

    def test_committed_example_loads(self) -> None:
        cfg = load_strategy_config(ROOT / "config" / "strategies" / "bos_choch.yaml")
        assert cfg.strategy == "bos_choch" and cfg.variant == "bos_entry_choch_exit"
        assert cfg.params["left_bars"] == 3 and cfg.params["max_swings"] == 200
        assert cfg.source.endswith("bos_choch.yaml")

    def test_missing_file(self, tmp_path: Path) -> None:
        with pytest.raises(ConfigError, match="cannot read"):
            load_strategy_config(tmp_path / "nope.yaml")


RISK_OK = """
limits:
  max_position_notional_usd: 5000
  max_order_notional_usd: 1000
  min_order_notional_usd: 100
  max_leverage: 1.0
  max_daily_loss_pct: 3.0
  drawdown_halt_pct: 15.0
  max_funding_rate_abs: 0.003
  max_realized_vol_multiple: 3.0
  stale_bar_intervals: 2
"""


class TestRiskLimits:
    def test_loads_decimals(self) -> None:
        r = RiskLimits.from_mapping(parse_yaml(RISK_OK))
        assert r.max_funding_rate_abs == Decimal("0.003")
        assert r.max_position_notional_usd == Decimal("5000")
        assert r.stale_bar_intervals == 2
        assert isinstance(r.max_leverage, Decimal)

    @pytest.mark.parametrize("key", RISK_LIMIT_KEYS)
    def test_every_limit_is_mandatory(self, key: str) -> None:
        text = "\n".join(line for line in RISK_OK.splitlines() if not line.strip().startswith(f"{key}:"))
        with pytest.raises(ConfigError, match=key):
            RiskLimits.from_mapping(parse_yaml(text))

    def test_unknown_or_invalid_values(self) -> None:
        with pytest.raises(ConfigError, match="unknown"):
            RiskLimits.from_mapping(parse_yaml(RISK_OK + "  martingale_factor: 2\n"))
        with pytest.raises(ConfigError, match="> 0"):
            RiskLimits.from_mapping(parse_yaml(RISK_OK.replace("max_leverage: 1.0", "max_leverage: 0")))
        with pytest.raises(ConfigError, match="integer"):
            RiskLimits.from_mapping(parse_yaml(RISK_OK.replace("stale_bar_intervals: 2", "stale_bar_intervals: 2.5")))
        with pytest.raises(ConfigError, match="exceeds"):
            RiskLimits.from_mapping(
                parse_yaml(RISK_OK.replace("min_order_notional_usd: 100", "min_order_notional_usd: 5000"))
            )
        with pytest.raises(ConfigError, match="number"):
            RiskLimits.from_mapping(parse_yaml(RISK_OK.replace("max_leverage: 1.0", "max_leverage: true")))

    def test_committed_phase1_file_matches_hypothesis_section_7(self) -> None:
        r = load_risk_limits(ROOT / "config" / "risk" / "phase1.yaml")
        assert r.max_position_notional_usd == Decimal("5000")
        assert r.max_order_notional_usd == Decimal("1000")
        assert r.min_order_notional_usd == Decimal("100")
        assert r.max_leverage == Decimal("1.0")
        assert r.max_daily_loss_pct == Decimal("3.0")
        assert r.drawdown_halt_pct == Decimal("15.0")
        assert r.max_funding_rate_abs == Decimal("0.003")
        assert r.max_realized_vol_multiple == Decimal("3.0")
        assert r.stale_bar_intervals == 2
        assert r.config_hash == config_hash(parse_yaml((ROOT / "config" / "risk" / "phase1.yaml").read_text()))
