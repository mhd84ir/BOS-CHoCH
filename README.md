# BOS / CHoCH Indicator for TradingView

اندیکاتور Break of Structure (BOS) و Change of Character (CHoCH) برای تحلیل ساختار بازار.

## نصب

1. فایل [`bos_choch.pine`](bos_choch.pine) را باز کنید.
2. محتوا را کپی کنید.
3. در TradingView به **Pine Editor** بروید، کد را Paste کنید.
4. روی **Add to Chart** کلیک کنید.

## تنظیمات

| پارامتر | پیش‌فرض | توضیح |
|---------|---------|-------|
| Left Bars | 3 | تعداد کندل سمت چپ برای تشخیص pivot |
| Right Bars | 3 | تعداد کندل سمت راست برای تشخیص pivot |
| Min Bars After Pivot | 5 | حداقل کندل بعد از تشکیل قله/دره قبل از تأیید BOS |
| Max Lines on Chart | 200 | حداکثر خطوط نمایش‌داده‌شده |
| Max Stored Swings | 200 | حداکثر pivot ذخیره‌شده (جلوگیری از کندی) |
| Show BOS / Show CHoCH | true | نمایش/عدم نمایش هر نوع رویداد |

## منطق

### BOS+
- یک **سقف (pivot high)** تشکیل می‌شود
- وقتی **close** بالاتر از آن سقف بسته شود → **BOS+**
- خط افقی: از **bar سقف** تا **bar شکست** در سطح قیمت سقف
- **کف BOS+** = پایین‌ترین `low` بین bar سقف و bar شکست

### بعد از BOS+ — دو حالت
1. **BOS+ دوباره** — سقف جدید شکل می‌گیرد و شکسته می‌شود
2. **CHoCH-** — اگر close زیر **کف BOS+** بسته شود

### CHoCH-
- خط افقی: از **bar کف** تا **bar شکست** در سطح کف
- **سقف CHoCH-** = بالاترین `high` بین bar کف و bar شکست

### بعد از CHoCH- — دو حالت
1. **BOS-** — کف جدید شکل می‌گیرد و شکسته می‌شود
2. **CHoCH+** — اگر close بالای **سقف CHoCH-** بسته شود

### BOS- / CHoCH+ (قرینه)
- **BOS-**: خط از bar دره تا bar شکست؛ **سقف** = max(high) همان بازه
- بعد از BOS-: BOS- دوباره **یا** CHoCH+ (شکست سقف)
- **CHoCH+**: خط از bar سقف تا bar شکست؛ **کف** = min(low) همان بازه
- بعد از CHoCH+: BOS+ **یا** CHoCH- (شکست کف)

### زنجیره
```
BOS+ → (BOS+ | CHoCH-) → CHoCH- → (BOS- | CHoCH+) → CHoCH+ → (BOS+ | CHoCH-) → ...
```

## Local Simulator

برای debug لوکال (بدون TradingView Premium) از شبیه‌ساز Python استفاده کنید.

### نصب

پروژه با [uv](https://docs.astral.sh/uv/) نصب می‌شود (فایل `requirements.txt` وجود ندارد). `--all-extras` بسته‌ی `yfinance` را هم نصب می‌کند که حالت `--symbol` به آن نیاز دارد:

```bash
uv sync --frozen --all-extras
```

### اجرا

```bash
# داده واقعی از yfinance
uv run python -m simulator.run --symbol EURUSD=X --interval 1h --bars 500

# fixture مصنوعی (تست قطعی)
uv run python -m simulator.run --fixture tests/fixtures/simple_bos_plus.csv

# پارامترهای سفارشی
uv run python -m simulator.run --symbol GBPUSD=X --left 3 --right 3 --min-bars 5
```

### خروجی

هر run در پوشه `output/` می‌نویسد:

| فایل | محتوا |
|------|-------|
| `events.json` | لیست رویدادهای BOS/CHoCH (machine-readable) |
| `chart.html` | **چارت تعاملی** — در مرورگر باز کنید (مثل TradingView) |
| `chart.png` | تصویر ثابت چارت |
| `report.txt` | خلاصه متنی |
| `zone_events.json` | لیست رویدادهای zone (machine-readable) |

### دیدن چارت

```bash
# خودکار در مرورگر باز می‌شود
uv run python -m simulator.run --symbol EURUSD=X --interval 1h --bars 500 --open

# یا دستی
open output/chart.html
```

### تست

```bash
uv run pytest tests/ -v
```

Fixtureها در `tests/fixtures/` سناریوهای مصنوعی با expected events دارند.

---

# Crypto perpetual-futures research platform (`cts/`) — English

The repository also hosts `cts/`, a research platform that asks one question honestly: **does the
BOS/CHoCH structure rule above have a statistically defensible edge on BTCUSDT perpetual futures
after realistic costs?** The design is the plan recorded at pre-registration; the hypothesis
family H1, its parameters, costs, thresholds and trial budget are frozen in
[`docs/HYPOTHESIS.md`](docs/HYPOTHESIS.md) (SHA-256 in `config/preregistration.json`; never
edited, deviations dated in [`docs/HYPOTHESIS_ERRATA.md`](docs/HYPOTHESIS_ERRATA.md)).

## Layout

| Package | Role |
|---|---|
| `simulator/` | the Pine-faithful structure engine (parity record: [`docs/PINE_PARITY.md`](docs/PINE_PARITY.md)) |
| `cts/core`, `cts/config` | frozen contracts (`Bar`, `Signal`, `OrderIntent`, `ApprovedOrder`, `Fill`, …), YAML configuration with content hashes |
| `cts/data` | Binance Vision ingestion → bronze → silver Parquet with quality flags, symbol registry, the locked test split ([`docs/DATA_NOTES.md`](docs/DATA_NOTES.md)) |
| `cts/features`, `cts/strategies`, `cts/portfolio` | causal structure signals, the H1 variants and five baselines, the Phase-1 allocator; the H3 portfolio strategies (`strategies/carry.py`), the H4 momentum strategies (`strategies/momentum.py`), the H5 time-series momentum strategies (`strategies/tsm.py`), the causal daily universe and the weights allocator (`portfolio/universe.py`, `portfolio/weights.py`) |
| `cts/risk`, `cts/execution` | the only minter of executable orders (approval ledger, audit), OMS and the bar-driven fill simulator ([`docs/RISK_POLICY.md`](docs/RISK_POLICY.md)) |
| `cts/backtest` | event-loop harness, artifacts, CLI ([`docs/BACKTEST_PROTOCOL.md`](docs/BACKTEST_PROTOCOL.md)) |
| `cts/validation`, `cts/analytics`, `cts/research` | trial registry, family map and hypothesis-document parser, bootstrap, deflated Sharpe, gate (`cts/validation`); metrics, decomposition, regimes, tear sheets (`cts/analytics`); the kill experiments (E0–E7 for H1, E0–E9 for H3/H4) and the campaign runner (`cts/research`) |

## Setup

The project is pinned to Python 3.13 with [uv](https://docs.astral.sh/uv/):

```bash
uv sync --frozen --all-extras
uv run pytest -q
```

Without `uv` on the PATH, an environment already built from `uv.lock` runs everything directly
(`.venv/bin/python -m pytest -q`, `.venv/bin/ruff check .`, `.venv/bin/python -m mypy`). There is no
`requirements.txt`: this is a virtual uv project (`[tool.uv] package = false`), never built or installed as a package,
and the environment itself is made only by `uv sync --frozen --all-extras`. CI runs these three and
`ruff format --check .` (`.github/workflows/ci.yml`). [`CLAUDE.md`](CLAUDE.md) lists the commands and the rules for working in this
repository.

The suite also runs in parallel with `pytest-xdist` (a dev dependency): `uv run pytest -q -n auto --dist loadfile`,
as CI runs it, or a fixed worker count such as `-n 3` on a machine with little memory. `--dist loadfile` keeps each
test file in one worker, so every module-scoped fixture is built once. When this was measured (E-64), every parallel
run decided the same outcome for every test as a serial run. Without `-n` the suite runs serially, which is the way
to look again at a failure.

Backfill the data (free, checksummed Binance Vision files, about 20 MB):

```bash
uv run python scripts/backfill.py --symbol BTCUSDT --start 2020-02 --end 2026-10 --dataset klines:1h --dataset markPriceKlines:1h --dataset fundingRate --report docs/data_quality_report.json
```

## Running a backtest

Every run is a **registered trial**: it is written to `state/trials.db` before the first bar is
processed and counts against the family's pre-registered budget when it reads the validation
split (the test split is locked and opened once, by the rule in `docs/HYPOTHESIS.md` §6).

```bash
uv run python -m cts.backtest --strategy bos_choch --variant bos_entry_choch_exit --split validation --costs 1.0
```

Artifacts land under `artifacts/runs/<trial_id>/` (configuration with hashes, equity, per-bar
log, fills, decisions, structure events, funding, metrics, risk audit).

A **symbol set** (several `--symbol` values, or `--symbols-file config/universe_screen.json`) runs
the same strategy on every symbol through one portfolio book and one equity curve
(`docs/BACKTEST_PROTOCOL.md` §9; symbols absent from `config/symbol_registry.csv` get their listed
window from `config/symbol_universe.csv`):

```bash
uv run python -m cts.backtest --strategy buy_hold --symbol ADAUSDT --symbol ATOMUSDT --symbol BTCUSDT --start 2021-02-01 --end 2021-04-01 --hypothesis-id H3-dev --purpose integration
```

A **portfolio strategy** of family H3 (`rank_carry`, `rank_carry_buffered`) or one of its baselines
(`market_ew`, `market_vol_targeted`, `naive_carry`, `btc_buy_hold`, `flat`), or of family H4
(`rank_momentum`, `rank_momentum_buffered` and their twin `naive_momentum`: cross-sectional price momentum on H3's
universe, envelope and costs, task E-51 — values fixed by `docs/HYPOTHESIS_H4.md`, **frozen at E-53**, **FAIL** at E8 on
its one decision-window run of 2026-11-04, `docs/decisions/gate_c_h4.md`), decides daily over the
causal universe of the set and is sized by the weights allocator (`docs/BACKTEST_PROTOCOL.md` §10;
every H3 parameter is fixed by the H3 pre-registration `docs/HYPOTHESIS_H3.md` — **frozen on 2026-10-28 (E-48)**: its
SHA-256 is in `config/preregistration_h3.json`, the user's decisions in `docs/decisions/h3_freeze.md`, deviations go to
`docs/HYPOTHESIS_H3_ERRATA.md`; its burn-in calibration is `docs/HYPOTHESIS_H3_calibration/`). Family H5
(`tsm_vol_scaled`, `tsm_vol_scaled_banded` and their twin `naive_tsm`: time-series momentum per symbol, volatility-scaled and
directional, at a 100,000 USD research scale, tasks E-54 and E-55) is fixed by `docs/HYPOTHESIS_H5.md`, **closed before its
freeze on 2026-11-07** (`docs/decisions/gate_c_h5.md`): its `H5-dev` runs are train-only, a validation read is refused, and
no decision-window run exists. Since E-57 (2026-11-08) the code reads the document's CLOSED status line
(`cts/backtest/splits.py::document_status`), and no trial at all, train-only included, is registered under `H5` or
`H5-dev`. Its burn-in calibration is `docs/HYPOTHESIS_H5_calibration/` (nothing there is evidence of anything), and the
user's sheet is `docs/decisions/h5_freeze.md`:

```bash
uv run python -m cts.backtest --strategy rank_carry --symbols-file config/universe_screen.json --start 2020-08-01 --end 2021-01-31T23:59:59.999Z --warmup-bars 2400 --execution-config config/execution/h3_research.yaml --risk-config config/risk/h3_dev.yaml --hypothesis-id H3-dev --purpose integration
```

The same burn-in run of an H4 strategy registers under `H4-dev` (train-only; every run made before `docs/HYPOTHESIS_H4.md`
was frozen ends on 2021-01-31, the day before the H4 decision window, and those 83 rows are in the registry at bootstrap):

```bash
uv run python -m cts.backtest --strategy rank_momentum --symbols-file config/universe_screen.json --start 2020-08-01 --end 2021-01-31T23:59:59.999Z --warmup-bars 2400 --execution-config config/execution/h3_research.yaml --risk-config config/risk/h3_dev.yaml --hypothesis-id H4-dev --purpose integration
```

`--exchange-step-sizes` (E-45) rounds fill quantities down to each symbol's exchange step size
(`config/symbol_universe.csv` `step_size`; symbols without one keep the execution config's `quantity_step`);
it is off by default in the CLI so that earlier runs reproduce, and `config.json` records the steps used. Decision-window
H3 runs pass it (the freeze decision B6): the campaign runner below turns it on by default for a validation-reading
window, reading `docs/HYPOTHESIS_H3.md` §8.1 `h3.execution_flags`.

## The kill experiments and the gate

```bash
uv run python scripts/experiments/run_e1_to_e7.py --reps 2000   # E0–E7 on the validation split
uv run python scripts/acceptance_gate.py                        # PASS / FAIL per variant against the frozen thresholds
```

Family H3 (E-46): the campaign of `docs/HYPOTHESIS_H3.md` §9 on a symbol set and its gate — every run goes through
the symbol-set harness (the family guards, the test-split lock and the ceiling apply). The document is frozen (E-48), so
the decision-window campaign under `H3` is admitted; the first run is the two §9 decision runs from a clean checkout of
the tagged commit (`h3-frozen`), against the program registry of the main checkout:

```bash
uv run python scripts/experiments/run_h3_campaign.py --dry-run                         # the plan and its trial ids
uv run python scripts/experiments/run_h3_campaign.py --window burn_in --hypothesis-id H3-dev --risk-config config/risk/h3_dev.yaml
uv run python scripts/experiments/run_h3_campaign.py --window decision --hypothesis-id H3 --risk-config config/risk/h3.yaml   # the decision window (step sizes on, from §8.1)
uv run python scripts/acceptance_gate.py --hypothesis docs/HYPOTHESIS_H3.md --hypothesis-id H3 --experiments-dir artifacts/experiments_h3
```

The runner is family-aware (E-52a): `--hypothesis-id H4` or `H4-dev` resolves `docs/HYPOTHESIS_H4.md` (**frozen at E-53**:
SHA-256 in `config/preregistration_h4.json`, the user's decisions in `docs/decisions/h4_freeze.md`), the `h4` trial
prefix, the document's risk and execution files (H3's, carried over) and `artifacts/experiments_h4/`; the H4 plan
has one variant, H4a `rank_momentum` (H4b `rank_momentum_buffered` was killed on the burn-in grid and spends no
validation-reading trial), six baselines (H3's five, whose twenty rows are adopted with `--adopt`, plus the new
`naive_momentum`), 27 trials at most,
the 18-point grid `lookback {7, 14, 28} × top_n {20, 30, 40} × quantile {20 %, 30 %}` and E3 under H1's reading. The
burn-in record of E-52a is `docs/HYPOTHESIS_H4_calibration/` (nothing there is evidence of anything):

```bash
uv run python scripts/experiments/run_h3_campaign.py --window burn_in --hypothesis-id H4-dev --spend-after-early-kill --grid always --inverted always   # train-only, H4-dev
uv run python scripts/acceptance_gate.py --hypothesis docs/HYPOTHESIS_H4.md --hypothesis-id H4 --experiments-dir artifacts/experiments_h4
```

**Outcome (2026-11-07).** Family H5 is **closed before its freeze**: both variants fired E6 on the burn-in grid, the kill
§2 pre-registers there, and the user decided that the rule stands (`docs/decisions/gate_c_h5.md`,
`docs/decisions/h5_freeze.md` A2). No validation-reading trial was spent, and nothing was frozen or run on the decision
window, so this says nothing about per-name trend after 2021. **The program after five families:** H1 FAIL, H2 withdrawn,
H3 FAIL, H4 FAIL, H5 closed before the freeze; rule R1's count `N` = 88; the test split stays locked.

**The next decision (2026-11-07).** Whether to pre-register a sixth family or to stop the family search is the user's, on
`docs/decisions/h6_proposal.md` (recommended: stop, with a closing record; if not, betting against volatility). Nothing there
is pre-registered and no task has started; its numbers are in `docs/decisions/h6_proposal_evidence/`.

**The program is closed (2026-11-08).** The user answered the proposal's §7 item 1 with «توقف، E-58» ("stop, E-58"):
the family search stops and the platform stays (`docs/decisions/program_closure.md`, E-58). Nothing is pre-registered
after H5: no sixth-family document exists and no validation-reading trial is spent. Rule R1's count stays `N` = 88 (H1
39, H3 48, H4 1, H5 0; 275 registry rows across all splits) and never resets, so any later proposal starts there; the
test split 2025-06-01 → 2026-10-15 stays locked and `config/test_split_opened.json` has never been written. The suite,
the registry bootstrap and the harness stay runnable. Since E-60 (2026-11-09, on the user's «بله، بساز», "yes, build
it") the code makes the decisions of H1, H3 and H4 binding (`config/family_decisions.json`): no new trial that reads the
validation split is registered under them and none of them unlocks the test split, train-only runs staying admitted, so
the validation-split and decision-window commands shown in this file are the record of how those runs were made and are
refused now.

**Outcome (2026-11-04).** The H4 decision-window campaign ran from a clean checkout of `b67f780` with the twenty H3
baseline rows adopted; its one decision run `h4-h4a-1x` passed E0, E2, E1, E3 and E9 and **fired E8** (three names,
TRB, AXS and SOL, 67.1 % of the net PnL), so §9 spent nothing further and Gate C is **FAIL** after one
validation-reading trial (`docs/decisions/gate_c_h4.md`; evidence `docs/decisions/gate_c_h4_evidence/`; rule R1's count
88). H4 is closed under `docs/HYPOTHESIS_H4.md` §11; the test split stays locked.

**Outcome (2026-11-03).** The decision-window campaign ran 2026-10-31 → 2026-11-03 from a clean checkout of `5627a20`
(47 trials, prefix `h3r2`, rule R1's count 87 at the gate) and Gate C is **FAIL for both variants**: H3a at E4 and E7,
H3b at E6 and E7 (`docs/decisions/gate_c_h3.md`; evidence `docs/decisions/gate_c_h3_evidence/`; the campaign's two
incidents in `docs/HYPOTHESIS_H3_ERRATA.md` E4 and E5). Errata of 2026-11-09 (E-59): the burn-in grid of §9's binding
order was never run, so H3b's 19 decision-window grid trials were spent out of order (`docs/HYPOTHESIS_H3_ERRATA.md` E6;
the gate record's statements to the contrary are corrected in `docs/decisions/gate_c_h3_errata.md`), and the verdict
and the counts are unchanged. H3 is closed under `docs/HYPOTHESIS_H3.md` §11; the test split stays locked.

The Stage 4 outcome is recorded in [`docs/decisions/gate_c.md`](docs/decisions/gate_c.md)
(evidence under `docs/decisions/gate_c_evidence/`). **Gate C failed for both H1 variants**: a
negative result, which the pre-registration treats as a valid outcome.
