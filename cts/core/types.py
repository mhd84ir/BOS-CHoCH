"""Core contracts shared by every ``cts`` module (plan section D.2).

Frozen dataclasses; :class:`~decimal.Decimal` for money and prices, ``int``
milliseconds UTC for time. Constructors validate what can be validated
locally and fail closed (``ValueError`` / ``TypeError``): a value that
violates its own invariant must never travel between modules. Cross-module
invariants (fills after decisions, approvals minted only by the risk engine)
are enforced where those modules meet (E-15, E-16, E-17).

Conventions
-----------
* A bar covers ``[open_time_ms, close_time_ms]`` with
  ``close_time_ms = open_time_ms + interval_ms - 1`` (see :mod:`cts.core.time`).
* ``quality_flag`` is the single primary flag of the silver layer (E-09); a bar
  whose OHLC is inconsistent **must** carry ``"invalid_ohlc"``: the stream keeps
  such rows (never dropped, plan F.4) but no module may mistake them for good
  bars.
* Money fields are ``Decimal``; a ``float`` is rejected at construction so that
  binary rounding cannot creep into accounting.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from decimal import Decimal
from enum import Enum
from typing import Final, Literal, Protocol, get_args

QualityFlag = Literal["ok", "gap_before", "duplicate", "zero_volume", "flash_wick", "invalid_ohlc", "mark_missing"]
StructureEventType = Literal["BOS+", "BOS-", "CHoCH+", "CHoCH-", "ZONE_VIOLATED"]
Direction = Literal["long", "short", "flat"]
Side = Literal["buy", "sell"]
OrderType = Literal["market", "limit"]

QUALITY_FLAGS: Final[frozenset[str]] = frozenset(get_args(QualityFlag))
STRUCTURE_EVENT_TYPES: Final[frozenset[str]] = frozenset(get_args(StructureEventType))
DIRECTIONS: Final[frozenset[str]] = frozenset(get_args(Direction))
SIDES: Final[frozenset[str]] = frozenset(get_args(Side))
ORDER_TYPES: Final[frozenset[str]] = frozenset(get_args(OrderType))

#: Leg states of the structure engine (``simulator.engine.LEG_*``), repeated here so that
#: ``cts`` contracts do not import the simulator.
LEG_STATES: Final[frozenset[int]] = frozenset({0, 1, 2, 3, 4})

ZERO: Final[Decimal] = Decimal(0)


class Regime(Enum):
    """Causal market regime label (plan C.3, E-12a/E-12b; definitions in docs/HYPOTHESIS.md §4)."""

    BULL_HIGH_VOL = "BULL_HIGH_VOL"
    BULL_LOW_VOL = "BULL_LOW_VOL"
    BEAR_HIGH_VOL = "BEAR_HIGH_VOL"
    BEAR_LOW_VOL = "BEAR_LOW_VOL"
    SIDEWAYS = "SIDEWAYS"
    UNKNOWN = "UNKNOWN"


# --------------------------------------------------------------------------------------
# validation helpers (module-private; every contract uses them in __post_init__)
# --------------------------------------------------------------------------------------


def _require_int(name: str, value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{name} must be an int, got {type(value).__name__}")
    return value


def _require_non_negative_int(name: str, value: object) -> int:
    v = _require_int(name, value)
    if v < 0:
        raise ValueError(f"{name} must be >= 0, got {v}")
    return v


def _require_str(name: str, value: object) -> str:
    if not isinstance(value, str) or not value:
        raise TypeError(f"{name} must be a non-empty str, got {value!r}")
    return value


def _require_bool(name: str, value: object) -> bool:
    if not isinstance(value, bool):
        raise TypeError(f"{name} must be a bool, got {type(value).__name__}")
    return value


def _require_decimal(name: str, value: object) -> Decimal:
    if not isinstance(value, Decimal):
        raise TypeError(f"{name} must be a Decimal, got {type(value).__name__}")
    if not value.is_finite():
        raise ValueError(f"{name} must be finite, got {value}")
    return value


def _require_positive_decimal(name: str, value: object) -> Decimal:
    v = _require_decimal(name, value)
    if v <= ZERO:
        raise ValueError(f"{name} must be > 0, got {v}")
    return v


def _require_non_negative_decimal(name: str, value: object) -> Decimal:
    v = _require_decimal(name, value)
    if v < ZERO:
        raise ValueError(f"{name} must be >= 0, got {v}")
    return v


def _require_optional_decimal(name: str, value: object) -> Decimal | None:
    return None if value is None else _require_decimal(name, value)


def _require_literal(name: str, value: object, allowed: frozenset[str]) -> str:
    if not isinstance(value, str) or value not in allowed:
        raise ValueError(f"{name} must be one of {sorted(allowed)}, got {value!r}")
    return value


def _require_float_unit_interval(name: str, value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise TypeError(f"{name} must be a float in [0, 1], got {type(value).__name__}")
    f = float(value)
    if not (0.0 <= f <= 1.0):  # also rejects NaN
        raise ValueError(f"{name} must be in [0, 1], got {value}")
    return f


def decimal_canonical(value: Decimal) -> str:
    """Canonical text of a Decimal for hashing: ``Decimal("1000.00")`` and ``Decimal("1E+3")`` → ``"1000"``.

    Purely textual (``format(..., "f")`` then strip trailing zeros): unlike
    ``Decimal.normalize()`` it never rounds to the context precision, so two
    values hash equal exactly when they are numerically equal.
    """
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return "0" if text in ("", "-0") else text


# --------------------------------------------------------------------------------------
# contracts
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Bar:
    """One OHLCV bar of one symbol, as yielded by :mod:`cts.data.loader`.

    ``quality_flag`` is the silver layer's primary flag. Any bar whose OHLC is
    inconsistent (``high < max(open, close)``, ``low > min(open, close)``, a
    non-positive price, a negative volume or trade count) must carry
    ``"invalid_ohlc"``; constructing it with any other flag raises.
    """

    open_time_ms: int
    close_time_ms: int
    symbol: str
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal
    quote_volume: Decimal
    num_trades: int
    quality_flag: str = "ok"

    def __post_init__(self) -> None:
        _require_int("open_time_ms", self.open_time_ms)
        _require_int("close_time_ms", self.close_time_ms)
        _require_int("num_trades", self.num_trades)
        _require_str("symbol", self.symbol)
        for name in ("open", "high", "low", "close", "volume", "quote_volume"):
            _require_decimal(name, getattr(self, name))
        _require_literal("quality_flag", self.quality_flag, QUALITY_FLAGS)
        if self.close_time_ms <= self.open_time_ms:
            raise ValueError(f"close_time_ms ({self.close_time_ms}) must be > open_time_ms ({self.open_time_ms})")
        if self.quality_flag != "invalid_ohlc" and not self.is_sane():
            raise ValueError(
                "inconsistent OHLCV must carry quality_flag='invalid_ohlc': "
                f"o={self.open} h={self.high} l={self.low} c={self.close} v={self.volume} "
                f"qv={self.quote_volume} n={self.num_trades} flag={self.quality_flag!r}"
            )

    def ohlc_is_consistent(self) -> bool:
        """``0 < low ≤ min(open, close)`` and ``high ≥ max(open, close)``."""
        if min(self.open, self.high, self.low, self.close) <= ZERO:
            return False
        return self.low <= min(self.open, self.close) and self.high >= max(self.open, self.close)

    def is_sane(self) -> bool:
        """OHLC consistent and volumes / trade count non-negative."""
        return self.ohlc_is_consistent() and self.volume >= ZERO and self.quote_volume >= ZERO and self.num_trades >= 0

    @property
    def interval_ms(self) -> int:
        return self.close_time_ms - self.open_time_ms + 1

    @property
    def is_ok(self) -> bool:
        return self.quality_flag == "ok"


@dataclass(frozen=True, slots=True)
class StructureSignal:
    """A structure event emitted by :mod:`cts.features.structure` at the close of its bar."""

    close_time_ms: int
    symbol: str
    event: str
    leg_after: int
    protect_level: Decimal | None
    zone_level: Decimal | None
    zone_is_demand: bool | None

    def __post_init__(self) -> None:
        _require_int("close_time_ms", self.close_time_ms)
        _require_str("symbol", self.symbol)
        _require_literal("event", self.event, STRUCTURE_EVENT_TYPES)
        if _require_int("leg_after", self.leg_after) not in LEG_STATES:
            raise ValueError(f"leg_after must be one of {sorted(LEG_STATES)}, got {self.leg_after}")
        _require_optional_decimal("protect_level", self.protect_level)
        _require_optional_decimal("zone_level", self.zone_level)
        if self.zone_is_demand is not None:
            _require_bool("zone_is_demand", self.zone_is_demand)


@dataclass(frozen=True, slots=True)
class Signal:
    """Strategy output: a target, never an order."""

    decision_time_ms: int
    symbol: str
    strategy_id: str
    target_direction: str
    strength: float

    def __post_init__(self) -> None:
        _require_int("decision_time_ms", self.decision_time_ms)
        _require_str("symbol", self.symbol)
        _require_str("strategy_id", self.strategy_id)
        _require_literal("target_direction", self.target_direction, DIRECTIONS)
        _require_float_unit_interval("strength", self.strength)


@dataclass(frozen=True, slots=True)
class OrderIntent:
    """Portfolio output: a desired change of exposure, still not executable."""

    decision_time_ms: int
    symbol: str
    strategy_id: str
    side: str
    notional_usd: Decimal
    reduce_only: bool
    order_type: str
    limit_price: Decimal | None

    def __post_init__(self) -> None:
        _require_int("decision_time_ms", self.decision_time_ms)
        _require_str("symbol", self.symbol)
        _require_str("strategy_id", self.strategy_id)
        _require_literal("side", self.side, SIDES)
        _require_positive_decimal("notional_usd", self.notional_usd)
        _require_bool("reduce_only", self.reduce_only)
        _require_literal("order_type", self.order_type, ORDER_TYPES)
        _require_optional_decimal("limit_price", self.limit_price)
        if self.order_type == "limit":
            if self.limit_price is None or self.limit_price <= ZERO:
                raise ValueError("a limit order needs a positive limit_price")
        elif self.limit_price is not None:
            raise ValueError("a market order must not carry a limit_price")

    def intent_hash(self) -> str:
        """SHA-256 over the canonical content; the approval ledger keys nonces by it (plan H.2)."""
        payload = {
            "decision_time_ms": self.decision_time_ms,
            "symbol": self.symbol,
            "strategy_id": self.strategy_id,
            "side": self.side,
            "notional_usd": decimal_canonical(self.notional_usd),
            "reduce_only": self.reduce_only,
            "order_type": self.order_type,
            "limit_price": None if self.limit_price is None else decimal_canonical(self.limit_price),
        }
        text = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class ApprovedOrder:
    """Minted only by ``RiskEngine.evaluate``; its nonce is written to the persisted approval ledger (plan H.2)."""

    client_order_id: str
    intent: OrderIntent
    notional_usd: Decimal
    nonce: str
    issued_at_ms: int

    def __post_init__(self) -> None:
        _require_str("client_order_id", self.client_order_id)
        if not isinstance(self.intent, OrderIntent):
            raise TypeError("intent must be an OrderIntent")
        _require_positive_decimal("notional_usd", self.notional_usd)
        if self.notional_usd > self.intent.notional_usd:
            raise ValueError("an approved notional cannot exceed the intent's notional")
        _require_str("nonce", self.nonce)
        _require_int("issued_at_ms", self.issued_at_ms)


@dataclass(frozen=True, slots=True)
class RiskDecision:
    """Outcome of ``RiskEngine.evaluate``: approved (with the embedded order) or not."""

    intent: OrderIntent
    approved: bool
    approved_notional_usd: Decimal
    reasons: tuple[str, ...]
    approved_order: ApprovedOrder | None

    def __post_init__(self) -> None:
        if not isinstance(self.intent, OrderIntent):
            raise TypeError("intent must be an OrderIntent")
        _require_bool("approved", self.approved)
        _require_non_negative_decimal("approved_notional_usd", self.approved_notional_usd)
        if not isinstance(self.reasons, tuple) or not all(isinstance(r, str) for r in self.reasons):
            raise TypeError("reasons must be a tuple of str")
        if self.approved:
            if self.approved_order is None:
                raise ValueError("an approved decision must embed its ApprovedOrder")
            if self.approved_order.intent != self.intent:
                raise ValueError("approved_order.intent must be the decision's intent")
            if self.approved_order.notional_usd != self.approved_notional_usd or self.approved_notional_usd <= ZERO:
                raise ValueError("approved_notional_usd must equal the approved order's positive notional")
        else:
            if self.approved_order is not None:
                raise ValueError("a rejected decision must not carry an ApprovedOrder")
            if self.approved_notional_usd != ZERO:
                raise ValueError("a rejected decision has approved_notional_usd == 0")


@dataclass(frozen=True, slots=True)
class Fill:
    client_order_id: str
    fill_time_ms: int
    symbol: str
    side: str
    price: Decimal
    quantity: Decimal
    fee_usd: Decimal
    is_maker: bool
    is_liquidation: bool

    def __post_init__(self) -> None:
        _require_str("client_order_id", self.client_order_id)
        _require_int("fill_time_ms", self.fill_time_ms)
        _require_str("symbol", self.symbol)
        _require_literal("side", self.side, SIDES)
        _require_positive_decimal("price", self.price)
        _require_positive_decimal("quantity", self.quantity)
        _require_non_negative_decimal("fee_usd", self.fee_usd)
        _require_bool("is_maker", self.is_maker)
        _require_bool("is_liquidation", self.is_liquidation)

    @property
    def notional_usd(self) -> Decimal:
        return self.price * self.quantity


@dataclass(frozen=True, slots=True)
class Position:
    """Signed position of one symbol; ``quantity > 0`` long, ``< 0`` short, ``== 0`` flat."""

    symbol: str
    quantity: Decimal
    entry_price: Decimal
    realized_pnl_usd: Decimal
    unrealized_pnl_usd: Decimal
    funding_paid_usd: Decimal
    updated_ms: int

    def __post_init__(self) -> None:
        _require_str("symbol", self.symbol)
        _require_decimal("quantity", self.quantity)
        _require_non_negative_decimal("entry_price", self.entry_price)
        _require_decimal("realized_pnl_usd", self.realized_pnl_usd)
        _require_decimal("unrealized_pnl_usd", self.unrealized_pnl_usd)
        _require_decimal("funding_paid_usd", self.funding_paid_usd)
        _require_int("updated_ms", self.updated_ms)
        if self.quantity == ZERO and self.unrealized_pnl_usd != ZERO:
            raise ValueError("a flat position has no unrealized PnL")
        if self.quantity != ZERO and self.entry_price <= ZERO:
            raise ValueError("an open position needs a positive entry_price")

    @classmethod
    def flat(cls, symbol: str, updated_ms: int = 0) -> Position:
        return cls(symbol, ZERO, ZERO, ZERO, ZERO, ZERO, updated_ms)

    @property
    def direction(self) -> str:
        if self.quantity > ZERO:
            return "long"
        if self.quantity < ZERO:
            return "short"
        return "flat"

    @property
    def is_flat(self) -> bool:
        return self.quantity == ZERO


class Strategy(Protocol):
    """A strategy sees bars, structure signals, the regime and its own position; it emits targets."""

    @property
    def strategy_id(self) -> str: ...

    def on_bar(
        self, bar: Bar, structure: StructureSignal | None, regime: Regime, position: Position
    ) -> Signal | None: ...

    def state_dict(self) -> dict[str, object]: ...

    def load_state(self, state: dict[str, object]) -> None: ...


#: Every frozen contract of plan D.2 (used by the frozen-ness test and by serializers).
CONTRACTS: Final[tuple[type, ...]] = (
    Bar,
    StructureSignal,
    Signal,
    OrderIntent,
    ApprovedOrder,
    RiskDecision,
    Fill,
    Position,
)

__all__ = [
    "CONTRACTS",
    "DIRECTIONS",
    "LEG_STATES",
    "ORDER_TYPES",
    "QUALITY_FLAGS",
    "SIDES",
    "STRUCTURE_EVENT_TYPES",
    "ZERO",
    "ApprovedOrder",
    "Bar",
    "Direction",
    "Fill",
    "OrderIntent",
    "OrderType",
    "Position",
    "QualityFlag",
    "Regime",
    "RiskDecision",
    "Side",
    "Signal",
    "Strategy",
    "StructureEventType",
    "StructureSignal",
    "decimal_canonical",
]
