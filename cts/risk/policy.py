"""Risk policy: the Phase 1 limit set of plan H.3 as a frozen, hashed object (plan task E-15).

Every limit value comes from ``config/risk/phase1.yaml`` through
:class:`~cts.config.loader.RiskLimits`, which refuses a missing key, so the
engine can never start with a limit undefined (plan H.3, last paragraph). The
symbol registry (E-09b) is part of the policy: intents on unknown symbols, or
opening / increasing exposure past ``delisted_after_ms``, are rejected while
reduce-only exits pass.

Abnormal-volatility limit (``max_realized_vol_multiple``): the plan divides the
trailing 24-bar realized volatility by "the validation-period mean". Inside a
validation run that constant would be a look-ahead, so Phase 1 uses a **causal
baseline**: the trailing mean of the same 24-bar series over the previous
``vol_baseline_window_bars`` (720) bars; a calibrated constant can be supplied
as ``realized_vol_baseline`` once H.4 has run (E-27). The limit is inactive
until the baseline window is full and the audit trail records that.

Halt-with-resume semantics (docs/RISK_POLICY.md §3, task E-33): the optional
limits ``drawdown_halt_cooldown_hours`` and ``drawdown_stop_pct`` are exposed
as :attr:`RiskPolicy.drawdown_halt_cooldown_ms` and
:attr:`RiskPolicy.drawdown_stop_fraction`; when the YAML leaves them out
(``config/risk/phase1.yaml``, family H1) both are ``None`` and the engine
behaves exactly as before.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Final

from cts.config.loader import OPTIONAL_RISK_LIMIT_KEYS, RiskLimits, config_hash, load_risk_limits
from cts.core.time import MS_PER_HOUR, interval_to_ms
from cts.data.symbol_registry import DEFAULT_REGISTRY_PATH, SymbolRegistry

DEFAULT_RISK_CONFIG_PATH: Final[Path] = Path(__file__).resolve().parents[2] / "config" / "risk" / "phase1.yaml"
VOL_WINDOW_BARS: Final[int] = 24
VOL_BASELINE_WINDOW_BARS: Final[int] = 720
VOL_CLEAR_MULTIPLE: Final[Decimal] = Decimal("2.0")
VOL_CLEAR_BARS: Final[int] = 2


class PolicyError(ValueError):
    """The policy is incomplete or inconsistent."""


@dataclass(frozen=True, slots=True)
class RiskPolicy:
    limits: RiskLimits
    registry: SymbolRegistry
    interval_ms: int
    realized_vol_baseline: Decimal | None = None
    vol_window_bars: int = VOL_WINDOW_BARS
    vol_baseline_window_bars: int = VOL_BASELINE_WINDOW_BARS
    vol_clear_multiple: Decimal = VOL_CLEAR_MULTIPLE
    vol_clear_bars: int = VOL_CLEAR_BARS
    policy_hash: str = field(init=False)

    def __post_init__(self) -> None:
        for name in RiskLimits.__slots__:
            if name in ("config_hash", "source") or name in OPTIONAL_RISK_LIMIT_KEYS:
                continue
            if getattr(self.limits, name) is None:
                raise PolicyError(f"risk limit {name!r} is undefined; the engine refuses to operate")
        if self.interval_ms <= 0:
            raise PolicyError("interval_ms must be positive")
        if self.realized_vol_baseline is not None and self.realized_vol_baseline <= 0:
            raise PolicyError("realized_vol_baseline must be positive when given")
        if self.vol_window_bars < 2 or self.vol_baseline_window_bars < 1 or self.vol_clear_bars < 1:
            raise PolicyError("volatility windows must be positive (vol_window_bars >= 2)")
        if self.vol_clear_multiple <= 0 or self.vol_clear_multiple > self.limits.max_realized_vol_multiple:
            raise PolicyError("vol_clear_multiple must lie in (0, max_realized_vol_multiple]")
        if len(self.registry) == 0:
            raise PolicyError("the symbol registry is empty")
        object.__setattr__(self, "policy_hash", config_hash(self.snapshot()))

    @classmethod
    def from_yaml(
        cls,
        path: str | Path = DEFAULT_RISK_CONFIG_PATH,
        *,
        registry: SymbolRegistry | None = None,
        registry_path: str | Path = DEFAULT_REGISTRY_PATH,
        interval: str = "1h",
        realized_vol_baseline: Decimal | None = None,
    ) -> RiskPolicy:
        return cls(
            limits=load_risk_limits(path),
            registry=registry if registry is not None else SymbolRegistry.load(registry_path),
            interval_ms=interval_to_ms(interval),
            realized_vol_baseline=realized_vol_baseline,
        )

    # ---- limit values (Decimal; percentages as given in the YAML, e.g. 3.0 = 3 %) -----------

    @property
    def max_position_notional_usd(self) -> Decimal:
        return self.limits.max_position_notional_usd

    @property
    def max_order_notional_usd(self) -> Decimal:
        return self.limits.max_order_notional_usd

    @property
    def min_order_notional_usd(self) -> Decimal:
        return self.limits.min_order_notional_usd

    @property
    def max_leverage(self) -> Decimal:
        return self.limits.max_leverage

    @property
    def max_daily_loss_fraction(self) -> Decimal:
        return self.limits.max_daily_loss_pct / Decimal(100)

    @property
    def drawdown_halt_fraction(self) -> Decimal:
        return self.limits.drawdown_halt_pct / Decimal(100)

    @property
    def halt_is_resumable(self) -> bool:
        """With a cooldown a halt pauses and resumes (RISK_POLICY.md §3); without one (``None``) it is permanent."""
        return self.limits.halt_is_resumable

    @property
    def drawdown_halt_cooldown_ms(self) -> int | None:
        hours = self.limits.drawdown_halt_cooldown_hours
        return None if hours is None else hours * MS_PER_HOUR

    @property
    def drawdown_stop_fraction(self) -> Decimal | None:
        """Permanent stop from the all-time peak (docs/RISK_POLICY.md §3); ``None`` when the YAML sets no stop level."""
        stop = self.limits.drawdown_stop_pct
        return None if stop is None else stop / Decimal(100)

    @property
    def max_funding_rate_abs(self) -> Decimal:
        return self.limits.max_funding_rate_abs

    @property
    def max_realized_vol_multiple(self) -> Decimal:
        return self.limits.max_realized_vol_multiple

    @property
    def stale_bar_intervals(self) -> int:
        return self.limits.stale_bar_intervals

    @property
    def stale_after_ms(self) -> int:
        return self.stale_bar_intervals * self.interval_ms

    def snapshot(self) -> dict[str, object]:
        """Every limit in force, for the audit line of each ``evaluate`` call (plan H.6)."""
        return {
            "max_position_notional_usd": str(self.limits.max_position_notional_usd),
            "max_order_notional_usd": str(self.limits.max_order_notional_usd),
            "min_order_notional_usd": str(self.limits.min_order_notional_usd),
            "max_leverage": str(self.limits.max_leverage),
            "max_daily_loss_pct": str(self.limits.max_daily_loss_pct),
            "drawdown_halt_pct": str(self.limits.drawdown_halt_pct),
            "drawdown_halt_cooldown_hours": self.limits.drawdown_halt_cooldown_hours,
            "drawdown_stop_pct": None if self.limits.drawdown_stop_pct is None else str(self.limits.drawdown_stop_pct),
            "max_funding_rate_abs": str(self.limits.max_funding_rate_abs),
            "max_realized_vol_multiple": str(self.limits.max_realized_vol_multiple),
            "stale_bar_intervals": self.limits.stale_bar_intervals,
            "interval_ms": self.interval_ms,
            "realized_vol_baseline": None if self.realized_vol_baseline is None else str(self.realized_vol_baseline),
            "vol_window_bars": self.vol_window_bars,
            "vol_baseline_window_bars": self.vol_baseline_window_bars,
            "vol_clear_multiple": str(self.vol_clear_multiple),
            "vol_clear_bars": self.vol_clear_bars,
            "limits_config_hash": self.limits.config_hash,
            "symbol_registry": sorted(self.registry),
        }


__all__ = [
    "DEFAULT_RISK_CONFIG_PATH",
    "VOL_BASELINE_WINDOW_BARS",
    "VOL_CLEAR_BARS",
    "VOL_CLEAR_MULTIPLE",
    "VOL_WINDOW_BARS",
    "PolicyError",
    "RiskPolicy",
]
