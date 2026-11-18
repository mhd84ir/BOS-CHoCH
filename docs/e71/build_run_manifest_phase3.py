"""E-71: build ``docs/e71/run_manifest_phase3.json``, every run of ``docs/e71/addendum_1_phase3_candidates.md``.

Run from the repository root::

    python docs/e71/build_run_manifest_phase3.py            # rewrite docs/e71/run_manifest_phase3.json
    python docs/e71/build_run_manifest_phase3.py --check    # exit 1 when the committed file differs

It reads the Phase-1 manifest for the nine voting coins (the coin rule is applied there and nowhere else) and the
table below, which is the addendum's section 4 as data. Nothing else is an input: no result, no market data. A
primary value runs at 1× and 2×, a neighbour at 1× only. Every entry registers under ``E71`` and is run by the
overlay runner (``scripts/experiments/e71_overlay_run.py``) through the launcher.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "docs" / "e71" / "run_manifest_phase3.json"
PHASE1 = ROOT / "docs" / "e71" / "run_manifest.json"

WINDOWS = {
    "w2002": ("2020-02-01", "2023-01-31T23:59:59.999Z"),
    "w2009": ("2020-09-01", "2023-01-31T23:59:59.999Z"),
}
#: the bases of docs/E71_PROTOCOL.md section 11.1
B1, B2, B3, B4 = (
    ("bos_choch", "leg_following"),
    ("bos_choch", "bos_entry_choch_exit"),
    ("donchian_20_55", "long_short"),
    ("buy_hold", "default"),
)
BOOKS = ("market_ew", "rank_carry_buffered", "rank_momentum")
#: (overlay, its parameter or None, the primary value, the two neighbours, the bases): the addendum's section 4
PER_COIN = (
    ("vol_scaled", "sigma_target", "0.60", ("0.40", "0.80"), (B1, B2, B3, B4)),
    ("loss_limit", "limit", "0.10", ("0.05", "0.15"), (B1, B2, B3)),
    ("regime_gate", None, None, (), (B1, B2, B3, B4)),
    ("loss_brake", "delta", "0.20", ("0.15", "0.25"), (B1, B2, B3, B4)),
)
BOOK = ("book_brake", "theta", "0.075", ("0.05", "0.10"), BOOKS)
COIN_ENVELOPE = ("config/risk/e71_signal_level.yaml", "config/execution/e71_signal_level.yaml")
BOOK_ENVELOPE = ("config/risk/h3.yaml", "config/execution/h3_research.yaml")
UNIVERSE_FILE = "config/universe_screen.json"


def tag(strategy: str, variant: str) -> str:
    return strategy if variant == "default" else f"{strategy}.{variant}"


def voting_coins() -> list[tuple[str, str]]:
    manifest = json.loads(PHASE1.read_text(encoding="utf-8"))
    return [(c["symbol"], c["tier"]) for c in manifest["coin_rule"]["coins"] if c["votes"]]


def entry(
    *,
    overlay: str,
    key: str | None,
    value: str | None,
    role: str,
    strategy: str,
    variant: str,
    costs: str,
    symbol: str | None,
    tier: str | None,
) -> dict[str, object]:
    book = symbol is None
    window = "w2002" if book else "w2009"
    risk, execution = BOOK_ENVELOPE if book else COIN_ENVELOPE
    label = overlay + ("" if value is None else value)
    where = "u237" if book else symbol
    return {
        "trial_id": f"e71-p3-{label}-{tag(strategy, variant)}-{where}-{window}-{'asis' if book else 'sig'}-{costs[0]}x",
        "step": "overlay_book" if book else "overlay",
        "harness": "set",
        "strategy": strategy,
        "variant": variant,
        "overlay": {"name": overlay, "params": {} if key is None else {key: value}},
        "role": role,  # primary | neighbour
        "symbol": None,
        "symbols_file": UNIVERSE_FILE if book else f"docs/e71/coins/{symbol}.txt",
        "tier": tier,
        "window": window,
        "start": WINDOWS[window][0],
        "end": WINDOWS[window][1],
        "envelope": "asis" if book else "sig",
        "risk_config": risk,
        "execution_config": execution,
        "warmup_bars": 8760,
        "exchange_step_sizes": book,
        "costs": costs,
        "hypothesis_id": "E71",
        "purpose": "e71-overlay" if costs == "1.0" else "e71-overlay-cost-sensitivity",
        "condition": None,
        "reproduces": None,
    }


def build() -> dict[str, object]:
    coins = voting_coins()
    runs: list[dict[str, object]] = []

    def cells(role: str, costs: tuple[str, ...]) -> None:
        for overlay, key, primary, neighbours, bases in PER_COIN:
            values = [primary] if role == "primary" else list(neighbours)
            for value in values:
                for strategy, variant in bases:
                    for symbol, tier in coins:
                        for c in costs:
                            runs.append(
                                entry(
                                    overlay=overlay,
                                    key=key,
                                    value=value,
                                    role=role,
                                    strategy=strategy,
                                    variant=variant,
                                    costs=c,
                                    symbol=symbol,
                                    tier=tier,
                                )
                            )

    def books(role: str, costs: tuple[str, ...]) -> None:
        overlay, key, primary, neighbours, bases = BOOK
        for value in [primary] if role == "primary" else list(neighbours):
            for strategy in bases:
                for c in costs:
                    runs.append(
                        entry(
                            overlay=overlay,
                            key=key,
                            value=value,
                            role=role,
                            strategy=strategy,
                            variant="default",
                            costs=c,
                            symbol=None,
                            tier=None,
                        )
                    )

    # every primary first (1x and 2x), then the neighbours (1x); the per-coin runs before the books
    cells("primary", ("1.0", "2.0"))
    cells("neighbour", ("1.0",))
    books("primary", ("1.0", "2.0"))
    books("neighbour", ("1.0",))
    for order, run in enumerate(runs, start=1):
        run["order"] = order
    ids = [str(r["trial_id"]) for r in runs]
    if len(set(ids)) != len(ids):
        raise SystemExit("duplicate trial ids in the manifest")
    variants = {(str(r["overlay"]), str(r["strategy"]), str(r["variant"])) for r in runs}
    counts: dict[str, int] = {}
    for run in runs:
        name = str(run["overlay"]["name"])  # type: ignore[index]
        counts[name] = counts.get(name, 0) + 1
    return {
        "task": "E-71",
        "protocol": "docs/E71_PROTOCOL.md",
        "addendum": "docs/e71/addendum_1_phase3_candidates.md",
        "phase": 3,
        "voting_coins": [c for c, _ in coins],
        "variants": len(variants),
        "counts": {
            "total": len(runs),
            "per_coin": sum(1 for r in runs if r["step"] == "overlay"),
            "book": sum(1 for r in runs if r["step"] == "overlay_book"),
            **dict(sorted(counts.items())),
        },
        "runs": runs,
    }


def render() -> str:
    return json.dumps(build(), indent=1, sort_keys=True, ensure_ascii=False) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="compare with the committed file instead of writing it")
    args = parser.parse_args(argv)
    text = render()
    if args.check:
        if not OUT.is_file() or OUT.read_text(encoding="utf-8") != text:
            print(f"{OUT} differs from what this script builds", file=sys.stderr)
            return 1
        print(f"{OUT} is what this script builds")
        return 0
    OUT.write_text(text, encoding="utf-8")
    built = json.loads(text)
    print(f"wrote {OUT}: {built['variants']} variants, {built['counts']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
