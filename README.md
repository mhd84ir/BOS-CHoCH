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
| Max Stored Swings | 500 | حداکثر pivot ذخیره‌شده (جلوگیری از کندی) |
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

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### اجرا

```bash
# داده واقعی از yfinance
python -m simulator.run --symbol EURUSD=X --interval 1h --bars 500

# fixture مصنوعی (تست قطعی)
python -m simulator.run --fixture tests/fixtures/simple_bos_plus.csv

# پارامترهای سفارشی
python -m simulator.run --symbol GBPUSD=X --left 3 --right 3 --min-bars 5
```

### خروجی

هر run در پوشه `output/` می‌نویسد:

| فایل | محتوا |
|------|-------|
| `events.json` | لیست رویدادهای BOS/CHoCH (machine-readable) |
| `chart.html` | **چارت تعاملی** — در مرورگر باز کنید (مثل TradingView) |
| `chart.png` | تصویر ثابت چارت |
| `report.txt` | خلاصه متنی |

### دیدن چارت

```bash
# خودکار در مرورگر باز می‌شود
python -m simulator.run --symbol EURUSD=X --interval 1h --bars 500 --open

# یا دستی
open output/chart.html
```

### تست

```bash
pytest tests/ -v
```

Fixtureها در `tests/fixtures/` سناریوهای مصنوعی با expected events دارند.
