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


def _as_bool(value: object, key: str, source: str) -> bool:
    if not isinstance(value, bool):
        raise ConfigError(f"{source}: {key!r} must be true or false, got {value!r}")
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

#: Optional keys of the Phase-2 envelope (docs/HYPOTHESIS_H3.md §7, task E-45; docs/RISK_POLICY.md §8). Each limit
#: exists only when its key is set; absent keys mean exactly the Phase-1 behaviour, so ``config/risk/phase1.yaml``
#: and its hash are untouched. Two groups must be set together: the three ``beta_*`` / BTC-equivalent keys (§7.4) and
#: the two ``delisting_*`` keys (§7.6, whose third trigger is the existing ``stale_bar_intervals``).
PHASE2_RISK_LIMIT_KEYS: Sequence[str] = (
    "per_asset_fraction_of_equity",
    "net_drift_fraction_of_equity_max",
    "btc_equivalent_exposure_fraction_max",
    "beta_lookback_decisions",
    "beta_min_pairs",
    "liquidity_cap_fraction_of_median_daily_volume",
    "delisting_missing_settlement_intervals",
    "delisting_zero_volume_bars",
)
BETA_LIMIT_KEYS: Sequence[str] = ("btc_equivalent_exposure_fraction_max", "beta_lookback_decisions", "beta_min_pairs")
DELISTING_WINDOW_KEYS: Sequence[str] = ("delisting_missing_settlement_intervals", "delisting_zero_volume_bars")

#: Optional key of the same-close accounting of ``max_leverage`` (docs/RISK_POLICY.md §2; task E-71, defect S3 of
#: docs/e71/defects/README.md; the owner's decision of 2026-11-16). A boolean. Absent ⇒ exactly the behaviour as it
#: was: the cap is checked against the filled book only. No risk file that a recorded run reads sets it, so every such
#: file's hash, every ``config.json`` and every recorded result are untouched by its existence. The one file that
#: sets it is E-71's measuring twin, ``config/risk/e71_signal_level_same_close.yaml``.
SAME_CLOSE_RISK_LIMIT_KEYS: Sequence[str] = ("leverage_counts_same_close_orders",)

#: Optional key that makes a risk flatten last until the book is flat (docs/RISK_POLICY.md §2; task E-71, defect S4
#: of docs/e71/defects/README.md; the owner's decision of 2026-11-17). A boolean. Absent ⇒ exactly the behaviour as
#: it was: the flatten is asked for once, at the close of the breach. No risk file a recorded run reads sets it.
FLATTEN_RISK_LIMIT_KEYS: Sequence[str] = ("flatten_until_flat",)

#: Optional key that feeds the warm-up bars to the abnormal-volatility state (docs/RISK_POLICY.md §2; task E-71,
#: defect S2 of docs/e71/defects/README.md; the owner's decision of 2026-11-17). A boolean. Absent ⇒ exactly the
#: behaviour as it was: the state sees in-window bars only, so the limit cannot act in a run's first 744 in-window
#: bars. No risk file a recorded run reads sets it.
WARMUP_RISK_LIMIT_KEYS: Sequence[str] = ("volatility_state_from_warmup",)

#: Optional key that lets a reduce-only exit be decided at a close at which the engine raised (docs/RISK_POLICY.md
#: §2, §4 and §5; task E-71, defect S14 of docs/e71/defects/README.md; the owner's decision of 2026-11-18). A boolean.
#: Absent ⇒ exactly the behaviour as it was: after an exception every further intent of that close is rejected, an
#: exit included. No risk file a recorded run reads sets it.
EXCEPTION_RISK_LIMIT_KEYS: Sequence[str] = ("exits_decided_after_exception",)

#: Every opt-in boolean of the risk file, in the order a snapshot or a ``config.json`` lists the ones that are set.
OPT_IN_RISK_LIMIT_KEYS: Sequence[str] = (
    *SAME_CLOSE_RISK_LIMIT_KEYS,
    *FLATTEN_RISK_LIMIT_KEYS,
    *WARMUP_RISK_LIMIT_KEYS,
    *EXCEPTION_RISK_LIMIT_KEYS,
)


@dataclass(frozen=True, slots=True)
class RiskLimits:
    """Every Phase-1 limit must be present: an undefined limit is a load error, never a default.

    Two keys are optional: ``drawdown_halt_cooldown_hours`` (int ≥ 1) makes a drawdown halt
    pause for that many hours and then resume automatically in a backtest, with the reference
    peak reset; ``drawdown_stop_pct`` (> ``drawdown_halt_pct``) adds a permanent stop measured from
    the all-time peak. Both are ``None`` when the YAML does not set them.

    The Phase-2 keys (:data:`PHASE2_RISK_LIMIT_KEYS`, docs/HYPOTHESIS_H3.md §7) are optional too and ``None``
    when unset: ``per_asset_fraction_of_equity`` (§7.2: the position cap becomes
    ``min(max_position_notional_usd, fraction × current equity)``), ``net_drift_fraction_of_equity_max``
    (§7.3), ``btc_equivalent_exposure_fraction_max`` with ``beta_lookback_decisions`` and ``beta_min_pairs``
    (§7.4), ``liquidity_cap_fraction_of_median_daily_volume`` (§7.5), and the delisting window's
    ``delisting_missing_settlement_intervals`` / ``delisting_zero_volume_bars`` (§7.6).

    ``leverage_counts_same_close_orders`` (:data:`SAME_CLOSE_RISK_LIMIT_KEYS`, docs/RISK_POLICY.md §2) is a
    boolean and ``None`` when unset. When true the leverage cap counts the opening orders already approved at the
    same close, and the opening leg of a reversal is not charged for the position its own closing leg closes.

    ``flatten_until_flat`` (:data:`FLATTEN_RISK_LIMIT_KEYS`, docs/RISK_POLICY.md §2) is a boolean and ``None`` when
    unset. When true a flatten that a halt, a stop or a daily-loss breach asked for is asked for again at every later
    close at which the breach still holds and a position is still open with no order waiting.

    ``volatility_state_from_warmup`` (:data:`WARMUP_RISK_LIMIT_KEYS`, docs/RISK_POLICY.md §2) is a boolean and
    ``None`` when unset. When true the harnesses feed the warm-up bars to the engine's abnormal-volatility state, and
    to nothing else of the engine, so the limit is warm at the first in-window close.

    ``exits_decided_after_exception`` (:data:`EXCEPTION_RISK_LIMIT_KEYS`, docs/RISK_POLICY.md §2) is a boolean and
    ``None`` when unset. When true a reduce-only intent that arrives after an exception of the same close is decided
    by the rule for exits instead of being rejected with every other intent of that close.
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
    per_asset_fraction_of_equity: Decimal | None = None
    net_drift_fraction_of_equity_max: Decimal | None = None
    btc_equivalent_exposure_fraction_max: Decimal | None = None
    beta_lookback_decisions: int | None = None
    beta_min_pairs: int | None = None
    liquidity_cap_fraction_of_median_daily_volume: Decimal | None = None
    delisting_missing_settlement_intervals: int | None = None
    delisting_zero_volume_bars: int | None = None
    leverage_counts_same_close_orders: bool | None = None
    flatten_until_flat: bool | None = None
    volatility_state_from_warmup: bool | None = None
    exits_decided_after_exception: bool | None = None

    @property
    def decides_exits_after_exception(self) -> bool:
        """True only when the YAML sets ``exits_decided_after_exception: true`` (unset and false: as it was)."""
        return self.exits_decided_after_exception is True

    @property
    def warms_volatility(self) -> bool:
        """True only when the YAML sets ``volatility_state_from_warmup: true`` (unset and false: as it was)."""
        return self.volatility_state_from_warmup is True

    @property
    def same_close_leverage(self) -> bool:
        """True only when the YAML sets ``leverage_counts_same_close_orders: true`` (unset and false: as it was)."""
        return self.leverage_counts_same_close_orders is True

    @property
    def reasks_flatten(self) -> bool:
        """True only when the YAML sets ``flatten_until_flat: true`` (unset and false: as it was)."""
        return self.flatten_until_flat is True

    @property
    def halt_is_resumable(self) -> bool:
        """True when a drawdown halt pauses (cooldown set) instead of ending the run (H1 semantics)."""
        return self.drawdown_halt_cooldown_hours is not None

    @property
    def beta_limit_enabled(self) -> bool:
        """The correlated-exposure factor of §7.4 exists (its three keys are set together or not at all)."""
        return self.btc_equivalent_exposure_fraction_max is not None

    @property
    def delisting_window_enabled(self) -> bool:
        """The causal delisting window of §7.6 exists (its two keys are set together or not at all)."""
        return self.delisting_missing_settlement_intervals is not None

    @property
    def phase2_keys_set(self) -> tuple[str, ...]:
        """The Phase-2 keys the YAML sets, in :data:`PHASE2_RISK_LIMIT_KEYS` order (empty for phase1.yaml)."""
        return tuple(k for k in PHASE2_RISK_LIMIT_KEYS if getattr(self, k) is not None)

    @classmethod
    def from_mapping(cls, data: Mapping[str, object], source: str = "<memory>") -> RiskLimits:
        limits_raw = _require_key(data, "limits", source)
        if not isinstance(limits_raw, Mapping):
            raise ConfigError(f"{source}: 'limits' must be a mapping")
        missing = [k for k in RISK_LIMIT_KEYS if k not in limits_raw]
        if missing:
            raise ConfigError(f"{source}: undefined risk limits {missing}; every limit must be set explicitly")
        known = (
            set(RISK_LIMIT_KEYS)
            | set(OPTIONAL_RISK_LIMIT_KEYS)
            | set(PHASE2_RISK_LIMIT_KEYS)
            | set(OPT_IN_RISK_LIMIT_KEYS)
        )
        unknown = sorted(set(map(str, limits_raw)) - known)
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
        phase2 = _Phase2Limits.parse(limits_raw, source)
        opt_in = {k: _as_bool(limits_raw[k], k, source) for k in OPT_IN_RISK_LIMIT_KEYS if k in limits_raw}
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
            per_asset_fraction_of_equity=phase2.per_asset_fraction_of_equity,
            net_drift_fraction_of_equity_max=phase2.net_drift_fraction_of_equity_max,
            btc_equivalent_exposure_fraction_max=phase2.btc_equivalent_exposure_fraction_max,
            beta_lookback_decisions=phase2.beta_lookback_decisions,
            beta_min_pairs=phase2.beta_min_pairs,
            liquidity_cap_fraction_of_median_daily_volume=phase2.liquidity_cap_fraction_of_median_daily_volume,
            delisting_missing_settlement_intervals=phase2.delisting_missing_settlement_intervals,
            delisting_zero_volume_bars=phase2.delisting_zero_volume_bars,
            leverage_counts_same_close_orders=opt_in.get("leverage_counts_same_close_orders"),
            flatten_until_flat=opt_in.get("flatten_until_flat"),
            volatility_state_from_warmup=opt_in.get("volatility_state_from_warmup"),
            exits_decided_after_exception=opt_in.get("exits_decided_after_exception"),
        )


@dataclass(frozen=True, slots=True)
class _Phase2Limits:
    """The parsed optional Phase-2 keys (docs/HYPOTHESIS_H3.md §7); an absent key stays ``None``."""

    per_asset_fraction_of_equity: Decimal | None
    net_drift_fraction_of_equity_max: Decimal | None
    btc_equivalent_exposure_fraction_max: Decimal | None
    beta_lookback_decisions: int | None
    beta_min_pairs: int | None
    liquidity_cap_fraction_of_median_daily_volume: Decimal | None
    delisting_missing_settlement_intervals: int | None
    delisting_zero_volume_bars: int | None

    @classmethod
    def parse(cls, limits_raw: Mapping[str, object], source: str) -> _Phase2Limits:
        def fraction(key: str) -> Decimal | None:
            if key not in limits_raw:
                return None
            value = _as_decimal(limits_raw[key], key, source)
            if not (0 < value <= 1):
                raise ConfigError(f"{source}: {key!r} must lie in (0, 1], got {value}")
            return value

        def count(key: str, minimum: int) -> int | None:
            if key not in limits_raw:
                return None
            value = _as_int(limits_raw[key], key, source)
            if value < minimum:
                raise ConfigError(f"{source}: {key!r} must be >= {minimum}, got {value}")
            return value

        beta_set = [k for k in BETA_LIMIT_KEYS if k in limits_raw]
        if beta_set and len(beta_set) != len(BETA_LIMIT_KEYS):
            raise ConfigError(f"{source}: the correlated-exposure keys {list(BETA_LIMIT_KEYS)} must be set together")
        lookback = count("beta_lookback_decisions", 2)
        pairs = count("beta_min_pairs", 2)
        if lookback is not None and pairs is not None and pairs > lookback:
            raise ConfigError(
                f"{source}: 'beta_min_pairs' ({pairs}) must not exceed beta_lookback_decisions ({lookback})"
            )
        delisting_set = [k for k in DELISTING_WINDOW_KEYS if k in limits_raw]
        if delisting_set and len(delisting_set) != len(DELISTING_WINDOW_KEYS):
            raise ConfigError(f"{source}: the delisting-window keys {list(DELISTING_WINDOW_KEYS)} must be set together")
        return cls(
            per_asset_fraction_of_equity=fraction("per_asset_fraction_of_equity"),
            net_drift_fraction_of_equity_max=fraction("net_drift_fraction_of_equity_max"),
            btc_equivalent_exposure_fraction_max=fraction("btc_equivalent_exposure_fraction_max"),
            beta_lookback_decisions=lookback,
            beta_min_pairs=pairs,
            liquidity_cap_fraction_of_median_daily_volume=fraction("liquidity_cap_fraction_of_median_daily_volume"),
            delisting_missing_settlement_intervals=count("delisting_missing_settlement_intervals", 1),
            delisting_zero_volume_bars=count("delisting_zero_volume_bars", 1),
        )


def load_risk_limits(path: str | Path) -> RiskLimits:
    return RiskLimits.from_mapping(load_yaml(path), source=str(path))


__all__ = [
    "BETA_LIMIT_KEYS",
    "DELISTING_WINDOW_KEYS",
    "EXCEPTION_RISK_LIMIT_KEYS",
    "FLATTEN_RISK_LIMIT_KEYS",
    "OPTIONAL_RISK_LIMIT_KEYS",
    "OPT_IN_RISK_LIMIT_KEYS",
    "PHASE2_RISK_LIMIT_KEYS",
    "RISK_LIMIT_KEYS",
    "SAME_CLOSE_RISK_LIMIT_KEYS",
    "WARMUP_RISK_LIMIT_KEYS",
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
