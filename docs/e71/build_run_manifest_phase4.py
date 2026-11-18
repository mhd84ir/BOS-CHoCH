"""E-71: build ``docs/e71/run_manifest_phase4.json``, the control runs of ``docs/e71/addendum_3_phase4_controls.md``
and of ``docs/e71/addendum_4_book_controls.md``.

Run from the repository root::

    python docs/e71/build_run_manifest_phase4.py            # rewrite docs/e71/run_manifest_phase4.json
    python docs/e71/build_run_manifest_phase4.py --check    # exit 1 when the committed file differs

It reads the Phase-1 manifest for the nine voting coins and for the trial ids of the runs it controls, and the
constants below, which are the two addenda as data. Nothing else is an input: no result, no market data. Every
entry registers under ``E71`` and is run by the overlay runner through the launcher.

* **lag** — the ``lagged`` control on every per-coin strategy that has a signal to delay, on the nine voting coins,
  primary window, signal-level envelope, 1×, at 1, 2, 4, 8 and 24 bars.
* **replay** — the ``replay`` control: the position path of three Phase-1 runs moved by five shifts drawn once with
  the seed below, each run through the engine on the coin's own bars.
* **book_lag** — the ``book_lagged`` control on the two primary books, as-is envelope, the books' window, 1×: their
  decisions handed to the allocator 1, 2, 4 and 8 closes late.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "docs" / "e71" / "run_manifest_phase4.json"
PHASE1 = ROOT / "docs" / "e71" / "run_manifest.json"

WINDOW = "w2009"
START, END = "2020-09-01", "2023-01-31T23:59:59.999Z"
#: the hourly bars of the window: 883 days
WINDOW_BARS = 883 * 24
ENVELOPE = ("config/risk/e71_signal_level.yaml", "config/execution/e71_signal_level.yaml")
#: the per-coin strategies of Phase 1 that have a signal to delay (buy_hold has none)
LAGGED_BASES = (
    ("bos_choch", "leg_following"),
    ("bos_choch", "bos_entry_choch_exit"),
    ("donchian_20_55", "long_short"),
    ("tsm_12_1", "long_short"),
    ("tsm_12_1", "long_flat"),
)
LAGS = (1, 2, 4, 8, 24)
#: the replay cross-check: the path of this strategy on the first coin of each tier, at shifts drawn once
REPLAY_SOURCE = ("bos_choch", "leg_following")
REPLAY_SEED = 20261017
REPLAY_SHIFTS = 5
MIN_SHIFT_BARS = 720
#: the books of addendum 4: the two primaries, the Phase-1 window and envelope of a book
BOOK_PRIMARIES = ("rank_carry_buffered", "rank_momentum")
BOOK_LAGS = (1, 2, 4, 8)
BOOK_WINDOW = "w2002"
BOOK_START = "2020-02-01"
BOOK_ENVELOPE = ("config/risk/h3.yaml", "config/execution/h3_research.yaml")
UNIVERSE_FILE = "config/universe_screen.json"


def tag(strategy: str, variant: str) -> str:
    return strategy if variant == "default" else f"{strategy}.{variant}"


def voting_coins() -> list[tuple[str, str]]:
    manifest = json.loads(PHASE1.read_text(encoding="utf-8"))
    return [(c["symbol"], c["tier"]) for c in manifest["coin_rule"]["coins"] if c["votes"]]


def replay_shifts() -> list[int]:
    rng = random.Random(REPLAY_SEED)
    return sorted(rng.sample(range(MIN_SHIFT_BARS, WINDOW_BARS - MIN_SHIFT_BARS + 1), REPLAY_SHIFTS))


def entry(
    *, trial_id: str, step: str, strategy: str, variant: str, overlay: dict[str, object], symbol: str, tier: str
) -> dict[str, object]:
    return {
        "trial_id": trial_id,
        "step": step,
        "harness": "set",
        "strategy": strategy,
        "variant": variant,
        "overlay": overlay,
        "role": "control",
        "symbol": None,
        "symbols_file": f"docs/e71/coins/{symbol}.txt",
        "tier": tier,
        "window": WINDOW,
        "start": START,
        "end": END,
        "envelope": "sig",
        "risk_config": ENVELOPE[0],
        "execution_config": ENVELOPE[1],
        "warmup_bars": 8760,
        "exchange_step_sizes": False,
        "costs": "1.0",
        "hypothesis_id": "E71",
        "purpose": "e71-control",
        "condition": None,
        "reproduces": None,
    }


def build() -> dict[str, object]:
    coins = voting_coins()
    runs: list[dict[str, object]] = []
    for strategy, variant in LAGGED_BASES:
        for lag in LAGS:
            for symbol, tier in coins:
                runs.append(
                    entry(
                        trial_id=f"e71-p4-lagged{lag}-{tag(strategy, variant)}-{symbol}-{WINDOW}-sig-1x",
                        step="lag",
                        strategy=strategy,
                        variant=variant,
                        overlay={"name": "lagged", "params": {"bars": str(lag)}},
                        symbol=symbol,
                        tier=tier,
                    )
                )
    first_of_tier: dict[str, str] = {}
    for symbol, tier in coins:
        first_of_tier.setdefault(tier, symbol)
    shifts = replay_shifts()
    for tier, symbol in first_of_tier.items():
        source = f"e71-p1-coin-{tag(*REPLAY_SOURCE)}-{symbol}-{WINDOW}-sig-1x"
        for shift in shifts:
            runs.append(
                entry(
                    trial_id=f"e71-p4-replay-{tag(*REPLAY_SOURCE)}-{symbol}-{WINDOW}-sig-1x-s{shift}",
                    step="replay",
                    strategy="buy_hold",
                    variant="default",
                    overlay={"name": "replay", "params": {"source": source, "shift": str(shift)}},
                    symbol=symbol,
                    tier=tier,
                )
            )
    # the books last: each is a run of the 237-symbol set
    for strategy in BOOK_PRIMARIES:
        for lag in BOOK_LAGS:
            book = entry(
                trial_id=f"e71-p4-book_lagged{lag}-{strategy}-u237-{BOOK_WINDOW}-asis-1x",
                step="book_lag",
                strategy=strategy,
                variant="default",
                overlay={"name": "book_lagged", "params": {"bars": str(lag)}},
                symbol="",
                tier="",
            )
            book.update(
                {
                    "symbols_file": UNIVERSE_FILE,
                    "tier": None,
                    "window": BOOK_WINDOW,
                    "start": BOOK_START,
                    "envelope": "asis",
                    "risk_config": BOOK_ENVELOPE[0],
                    "execution_config": BOOK_ENVELOPE[1],
                    "exchange_step_sizes": True,
                }
            )
            runs.append(book)
    for order, run in enumerate(runs, start=1):
        run["order"] = order
    ids = [str(r["trial_id"]) for r in runs]
    if len(set(ids)) != len(ids):
        raise SystemExit("duplicate trial ids in the manifest")
    return {
        "task": "E-71",
        "protocol": "docs/E71_PROTOCOL.md",
        "addendum": "docs/e71/addendum_3_phase4_controls.md",
        "addendum_books": "docs/e71/addendum_4_book_controls.md",
        "phase": 4,
        "voting_coins": [c for c, _ in coins],
        "lags": list(LAGS),
        "book_lags": list(BOOK_LAGS),
        "replay": {"seed": REPLAY_SEED, "shifts": shifts, "window_bars": WINDOW_BARS, "coins": first_of_tier},
        "counts": {
            "total": len(runs),
            "lag": sum(1 for r in runs if r["step"] == "lag"),
            "replay": sum(1 for r in runs if r["step"] == "replay"),
            "book_lag": sum(1 for r in runs if r["step"] == "book_lag"),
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
    print(f"wrote {OUT}: {built['counts']}, replay shifts {built['replay']['shifts']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
