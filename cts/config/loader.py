"""YAML strategy / risk configuration → frozen dataclasses with a SHA-256 ``config_hash`` (plan task E-08).

The hash is computed over the *parsed* YAML document rendered as canonical
JSON (sorted keys, no insignificant whitespace), so key order, comments and
formatting do not change it while any value change does. Every trial stores
the hash (plan G.7); the risk engine refuses to run with a limit undefined
(plan H.3), which :func:`load_risk_limits` enforces at load time.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from types import MappingProxyType

import yaml


class ConfigError(ValueError):
    """A configuration file is missing, malformed or incomplete."""


# --------------------------------------------------------------------------------------
# generic machinery
# --------------------------------------------------------------------------------------


def load_yaml(path: str | Path) -> Mapping[str, object]:
    """``yaml.safe_load`` of a file that must contain a mapping at the top level."""
    p = Path(path)
    try:
        text = p.read_text(encoding="utf-8")
    except OSError as exc:
        raise ConfigError(f"cannot read {p}: {exc}") from exc
    return parse_yaml(text, source=str(p))


def parse_yaml(text: str, source: str = "<memory>") -> Mapping[str, object]:
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise ConfigError(f"{source}: invalid YAML: {exc}") from exc
    if not isinstance(data, dict):
        raise ConfigError(f"{source}: top level must be a mapping, got {type(data).__name__}")
    if not all(isinstance(k, str) for k in data):
        raise ConfigError(f"{source}: every top-level key must be a string")
    return data


def freeze(obj: object) -> object:
    """Deep read-only view: dict → ``MappingProxyType``, list/tuple → tuple, scalars unchanged."""
    if isinstance(obj, Mapping):
        return MappingProxyType({str(k): freeze(v) for k, v in obj.items()})
    if isinstance(obj, list | tuple):
        return tuple(freeze(v) for v in obj)
    return obj


def thaw(obj: object) -> object:
    """Inverse of :func:`freeze` for JSON rendering (Decimal → canonical text)."""
    if isinstance(obj, Mapping):
        return {str(k): thaw(v) for k, v in obj.items()}
    if isinstance(obj, list | tuple):
        return [thaw(v) for v in obj]
    if isinstance(obj, Decimal):
        return format(obj, "f")
    return obj


def canonical_json(obj: object) -> str:
    return json.dumps(thaw(obj), sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def config_hash(obj: object) -> str:
    """SHA-256 hex digest of :func:`canonical_json`; stable under key reordering, sensitive to any value."""
    return hashlib.sha256(canonical_json(obj).encode("utf-8")).hexdigest()


def _require_key(data: Mapping[str, object], key: str, source: str) -> object:
    if key not in data:
        raise ConfigError(f"{source}: missing required key {key!r}")
    return data[key]


def _as_str(value: object, key: str, source: str) -> str:
    if not isinstance(value, str) or not value:
        raise ConfigError(f"{source}: {key!r} must be a non-empty string, got {value!r}")
    return value


def _as_int(value: object, key: str, source: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ConfigError(f"{source}: {key!r} must be an integer, got {value!r}")
    return value


def _as_decimal(value: object, key: str, source: str) -> Decimal:
    """ints, floats and numeric strings become Decimal (floats via their shortest repr)."""
    if isinstance(value, bool) or value is None:
        raise ConfigError(f"{source}: {key!r} must be a number, got {value!r}")
    try:
        d = Decimal(str(value)) if isinstance(value, int | float | str) else None
    except InvalidOperation:
        d = None
    if d is None or not d.is_finite():
        raise ConfigError(f"{source}: {key!r} must be a finite number, got {value!r}")
    return d


# --------------------------------------------------------------------------------------
# strategy configuration
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class StrategyConfig:
    """``strategy`` + ``variant`` identify the rule, ``params`` are its parameters (read-only mapping)."""

    strategy: str
    variant: str
    params: Mapping[str, object]
    config_hash: str
    source: str = "<memory>"

    @property
    def strategy_id(self) -> str:
        return f"{self.strategy}/{self.variant}"

    @classmethod
    def from_mapping(cls, data: Mapping[str, object], source: str = "<memory>") -> StrategyConfig:
        strategy = _as_str(_require_key(data, "strategy", source), "strategy", source)
        variant = _as_str(_require_key(data, "variant", source), "variant", source)
        params_raw = data.get("params", {})
        if not isinstance(params_raw, Mapping):
            raise ConfigError(f"{source}: 'params' must be a mapping")
        params = freeze(params_raw)
        assert isinstance(params, Mapping)
        return cls(strategy, variant, params, config_hash(data), source)


def load_strategy_config(path: str | Path) -> StrategyConfig:
    return StrategyConfig.from_mapping(load_yaml(path), source=str(path))


# --------------------------------------------------------------------------------------
# risk limits (Phase 1 set, plan H.3; the RiskPolicy of E-15 is built from this)
# --------------------------------------------------------------------------------------

RISK_LIMIT_KEYS: Sequence[str] = (
    "max_position_notional_usd",
    "max_order_notional_usd",
    "min_order_notional_usd",
    "max_leverage",
    "max_daily_loss_pct",
    "drawdown_halt_pct",
    "max_funding_rate_abs",
    "max_realized_vol_multiple",
    "stale_bar_intervals",
)

#: Optional keys of the halt-with-resume semantics (docs/RISK_POLICY.md §3, task E-33). Absent ⇒ exactly the
#: Phase 1 behaviour (a halt is permanent for the rest of a backtest and there is no separate stop level), so
#: ``config/risk/phase1.yaml`` and its hash are untouched by their existence.
OPTIONAL_RISK_LIMIT_KEYS: Sequence[str] = ("drawdown_halt_cooldown_hours", "drawdown_stop_pct")


@dataclass(frozen=True, slots=True)
class RiskLimits:
    """Every Phase-1 limit must be present: an undefined limit is a load error, never a default.

    Two keys are optional: ``drawdown_halt_cooldown_hours`` (int ≥ 1) makes a drawdown halt
    pause for that many hours and then resume automatically in a backtest, with the reference
    peak reset; ``drawdown_stop_pct`` (> ``drawdown_halt_pct``) adds a permanent stop measured from
    the all-time peak. Both are ``None`` when the YAML does not set them.
    """

    max_position_notional_usd: Decimal
    max_order_notional_usd: Decimal
    min_order_notional_usd: Decimal
    max_leverage: Decimal
    max_daily_loss_pct: Decimal
    drawdown_halt_pct: Decimal
    max_funding_rate_abs: Decimal
    max_realized_vol_multiple: Decimal
    stale_bar_intervals: int
    config_hash: str
    source: str = "<memory>"
    drawdown_halt_cooldown_hours: int | None = None
    drawdown_stop_pct: Decimal | None = None

    @property
    def halt_is_resumable(self) -> bool:
        """True when a drawdown halt pauses (cooldown set) instead of ending the run (H1 semantics)."""
        return self.drawdown_halt_cooldown_hours is not None

    @classmethod
    def from_mapping(cls, data: Mapping[str, object], source: str = "<memory>") -> RiskLimits:
        limits_raw = _require_key(data, "limits", source)
        if not isinstance(limits_raw, Mapping):
            raise ConfigError(f"{source}: 'limits' must be a mapping")
        missing = [k for k in RISK_LIMIT_KEYS if k not in limits_raw]
        if missing:
            raise ConfigError(f"{source}: undefined risk limits {missing}; every limit must be set explicitly")
        unknown = sorted(set(map(str, limits_raw)) - set(RISK_LIMIT_KEYS) - set(OPTIONAL_RISK_LIMIT_KEYS))
        if unknown:
            raise ConfigError(f"{source}: unknown risk limits {unknown}")
        dec = {k: _as_decimal(limits_raw[k], k, source) for k in RISK_LIMIT_KEYS if k != "stale_bar_intervals"}
        for k, v in dec.items():
            if v <= 0:
                raise ConfigError(f"{source}: {k!r} must be > 0, got {v}")
        stale = _as_int(limits_raw["stale_bar_intervals"], "stale_bar_intervals", source)
        if stale < 1:
            raise ConfigError(f"{source}: 'stale_bar_intervals' must be >= 1")
        if dec["min_order_notional_usd"] > dec["max_order_notional_usd"]:
            raise ConfigError(f"{source}: min_order_notional_usd exceeds max_order_notional_usd")
        if dec["max_order_notional_usd"] > dec["max_position_notional_usd"]:
            raise ConfigError(f"{source}: max_order_notional_usd exceeds max_position_notional_usd")
        cooldown: int | None = None
        if "drawdown_halt_cooldown_hours" in limits_raw:
            cooldown = _as_int(limits_raw["drawdown_halt_cooldown_hours"], "drawdown_halt_cooldown_hours", source)
            if cooldown < 1:
                raise ConfigError(f"{source}: 'drawdown_halt_cooldown_hours' must be >= 1, got {cooldown}")
        stop: Decimal | None = None
        if "drawdown_stop_pct" in limits_raw:
            stop = _as_decimal(limits_raw["drawdown_stop_pct"], "drawdown_stop_pct", source)
            if stop <= dec["drawdown_halt_pct"]:
                raise ConfigError(
                    f"{source}: 'drawdown_stop_pct' ({stop}) must exceed drawdown_halt_pct ({dec['drawdown_halt_pct']})"
                )
        return cls(
            max_position_notional_usd=dec["max_position_notional_usd"],
            max_order_notional_usd=dec["max_order_notional_usd"],
            min_order_notional_usd=dec["min_order_notional_usd"],
            max_leverage=dec["max_leverage"],
            max_daily_loss_pct=dec["max_daily_loss_pct"],
            drawdown_halt_pct=dec["drawdown_halt_pct"],
            max_funding_rate_abs=dec["max_funding_rate_abs"],
            max_realized_vol_multiple=dec["max_realized_vol_multiple"],
            stale_bar_intervals=stale,
            config_hash=config_hash(data),
            source=source,
            drawdown_halt_cooldown_hours=cooldown,
            drawdown_stop_pct=stop,
        )


def load_risk_limits(path: str | Path) -> RiskLimits:
    return RiskLimits.from_mapping(load_yaml(path), source=str(path))


__all__ = [
    "OPTIONAL_RISK_LIMIT_KEYS",
    "RISK_LIMIT_KEYS",
    "ConfigError",
    "RiskLimits",
    "StrategyConfig",
    "canonical_json",
    "config_hash",
    "freeze",
    "load_risk_limits",
    "load_strategy_config",
    "load_yaml",
    "parse_yaml",
    "thaw",
]
