"""Regenerate the committed Binance Vision sample ZIPs (plan task E-09; no network).

Run from the repository root::

    uv run python tests/fixtures/vision/make_fixtures.py

Every row below was copied from a real file downloaded from data.binance.vision
on 2026-10-15 (BTCUSDT futures/um), then anomalies were injected so that the
silver flags have something to find. The ZIPs are written with a fixed
timestamp so regeneration is byte-identical; each gets a real ``.CHECKSUM``
(``<sha256>  <filename>``) computed here.

Fixtures
--------
``BTCUSDT-1h-2020-02.zip``            klines, **no header** (2020-era layout), 30 clean rows
                                        2020-02-01 00:00 → 2020-02-02 05:00 UTC.
``BTCUSDT-1h-2025-03.zip``            klines, **with header** (current layout), the full real month
                                        (744 rows, 2025-03-01 00:00 → 2025-03-31 23:00 UTC, read from the
                                        backfilled raw ZIP under ``data/raw``) with injected anomalies:
                                          * duplicate of 1740805200000 placed *before* the real row,
                                            with a smaller ``count`` (silver keeps the larger count);
                                          * rows 1740823200000 and 1740826800000 removed → the row at
                                            1740830400000 is ``gap_before`` with 2 missing bars;
                                          * 1740841200000: volume / quote volume / count set to 0 → ``zero_volume``;
                                          * 1740859200000: high raised to 90000.00 → ``flash_wick`` (5.3 % wick);
                                          * 1740877200000: low raised to 86400.00 (> close, > high) → ``invalid_ohlc``.
                                        743 rows in all; 742 bars after the duplicate is dropped.
``markPriceKlines/BTCUSDT-1h-2025-03.zip``  mark-price klines of the same month, verbatim (744 rows, with
                                        header; zero volume by construction). It lives in a sub-directory
                                        because Vision gives klines and mark klines the same basename;
                                        ``LocalFetcher`` looks in ``<dataset>/`` first.
``BTCUSDT-fundingRate-2025-03.zip``   funding of the same month, verbatim (93 settlements, with header).
``BTCUSDT-fundingRate-2026-09.zip``   funding, with header, 12 real rows (settlements carry the real
                                        millisecond jitter, e.g. ``1788220800005``) plus:
                                          * a second row for 1788278400000 with a different rate → ``duplicate``;
                                          * an extra settlement at 1788494400000 (04:00, 4 h after 00:00 while the
                                            declared interval is 8 h) → ``interval_anomaly`` on it and its successor.
"""

from __future__ import annotations

import hashlib
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
RAW = ROOT / "data" / "raw" / "binance_vision" / "futures_um" / "BTCUSDT"
ZIP_DATE = (2026, 10, 15, 0, 0, 0)
MARCH = "2025-03"

KLINES_2020_02 = """\
1580515200000,9364.50,9407.14,9357.42,9394.21,4692.986,1580518799999,44028166.69423,9060,2396.962,22486856.19133,0
1580518800000,9394.20,9445.52,9388.39,9439.84,5907.632,1580522399999,55616424.04729,10977,3061.587,28823482.82158,0
1580522400000,9439.81,9477.76,9417.44,9452.51,7428.672,1580525999999,70218478.41524,13973,3937.896,37223372.99884,0
1580526000000,9452.51,9468.00,9412.03,9441.56,4982.520,1580529599999,47017321.03822,8473,2328.249,21974570.11061,0
1580529600000,9441.60,9460.55,9410.00,9411.63,4128.396,1580533199999,38971681.80289,7393,2022.965,19099958.22674,0
1580533200000,9412.22,9427.29,9394.98,9394.99,3575.098,1580536799999,33649638.50362,5601,1511.943,14232442.55213,0
1580536800000,9395.00,9421.88,9391.49,9405.86,2954.378,1580540399999,27789366.57005,4711,1622.191,15258324.73651,0
1580540400000,9406.48,9469.00,9406.39,9434.58,4942.814,1580543999999,46664175.80430,9705,2851.528,26921192.83356,0
1580544000000,9434.58,9438.07,9391.81,9397.61,4817.524,1580547599999,45333771.32620,9226,2160.458,20329074.14026,0
1580547600000,9397.61,9407.00,9363.11,9397.11,5580.790,1580551199999,52364068.53475,10603,2771.089,26001195.22309,0
1580551200000,9397.48,9415.00,9368.47,9388.75,3800.866,1580554799999,35688097.22905,7466,1880.907,17661008.35401,0
1580554800000,9387.63,9393.90,9335.00,9364.88,6399.962,1580558399999,59878483.98856,28835,2678.178,25056853.95798,0
1580558400000,9364.88,9377.00,9306.00,9322.51,5936.710,1580561999999,55427136.02834,13850,2620.470,24469076.40011,0
1580562000000,9322.50,9379.96,9315.00,9353.03,5264.334,1580565599999,49251279.10010,10248,2791.667,26117871.70583,0
1580565600000,9353.01,9360.65,9312.68,9356.68,6031.562,1580569199999,56314801.06780,11707,2984.211,27865131.40129,0
1580569200000,9356.35,9384.65,9337.36,9340.78,4537.073,1580572799999,42477915.41192,9292,2210.298,20697889.96953,0
1580572800000,9341.58,9416.00,9334.67,9411.96,6216.614,1580576399999,58332507.10917,12973,3455.076,32424398.84159,0
1580576400000,9411.97,9430.00,9386.12,9389.27,5682.039,1580579999999,53453388.93821,11710,2933.066,27595230.88767,0
1580580000000,9388.71,9410.47,9366.00,9397.70,2919.560,1580583599999,27422075.48704,6210,1313.566,12338046.47824,0
1580583600000,9397.78,9399.52,9360.05,9374.46,2830.392,1580587199999,26541890.50969,5459,1265.225,11865192.13951,0
1580587200000,9375.00,9398.98,9361.15,9388.01,2170.548,1580590799999,20364278.13354,3938,1134.144,10641465.14183,0
1580590800000,9388.65,9389.23,9375.00,9387.73,1505.140,1580594399999,14120908.25339,2969,733.073,6877945.10950,0
1580594400000,9387.73,9412.00,9354.52,9386.36,2911.194,1580597999999,27335115.06876,7569,1436.632,13491695.68419,0
1580598000000,9386.36,9421.40,9386.36,9392.74,3823.481,1580601599999,35949893.81840,7621,2222.708,20899680.19830,0
1580601600000,9392.99,9394.01,9329.96,9338.81,4482.069,1580605199999,41951771.55093,9483,1885.557,17649487.43738,0
1580605200000,9339.20,9356.72,9320.00,9341.44,3393.720,1580608799999,31692563.43019,6267,1659.253,15495056.92288,0
1580608800000,9344.03,9344.03,9252.66,9276.50,9497.860,1580612399999,88202841.99305,19267,4164.587,38672817.49941,0
1580612400000,9277.02,9303.00,9254.98,9274.37,3977.758,1580615999999,36903243.89795,6269,1785.575,16566826.50872,0
1580616000000,9273.84,9339.00,9160.01,9327.95,17233.578,1580619599999,159512215.34462,35603,8325.554,77112976.65319,0
1580619600000,9328.96,9349.80,9307.00,9319.00,5433.970,1580623199999,50653920.45921,9777,2751.541,25651682.66723,0
"""

FUNDING_2026_09 = """\
calc_time,funding_interval_hours,last_funding_rate
1788220800005,8,0.00008482
1788249600000,8,0.00010000
1788278400000,8,0.00003844
1788278400000,8,0.00003900
1788307200000,8,0.00007995
1788336000001,8,0.00007998
1788364800005,8,0.00003819
1788393600000,8,0.00007287
1788422400000,8,0.00005866
1788451200000,8,0.00008893
1788480000000,8,0.00008558
1788494400000,8,0.00001234
1788508800000,8,0.00006498
1788537600009,8,0.00004455
"""

EMBEDDED: dict[str, tuple[str, str]] = {
    "BTCUSDT-1h-2020-02.zip": ("BTCUSDT-1h-2020-02.csv", KLINES_2020_02),
    "BTCUSDT-fundingRate-2026-09.zip": ("BTCUSDT-fundingRate-2026-09.csv", FUNDING_2026_09),
}


def _read_raw_csv(relative: str) -> list[str]:
    """Lines of the single CSV member of a backfilled raw ZIP (header included)."""
    path = RAW / relative
    if not path.is_file():
        raise SystemExit(f"{path} is missing: run scripts/backfill.py for {MARCH} before regenerating the fixtures")
    with zipfile.ZipFile(path) as zf:
        (member,) = zf.namelist()
        return zf.read(member).decode("utf-8").splitlines()


def _inject_march_anomalies(lines: list[str]) -> list[str]:
    """Apply the documented anomalies to the real March 2025 klines (header first)."""
    header, rows = lines[0], lines[1:]
    assert header.startswith("open_time,"), header
    out: list[str] = []
    for row in rows:
        f = row.split(",")
        open_ms = int(f[0])
        if open_ms in (1740823200000, 1740826800000):
            continue  # gap of two bars
        if open_ms == 1740805200000:
            dup = list(f)
            dup[4], dup[5], dup[7], dup[8] = "85545.00", "6266.000", "537786219.00000", "100"
            out.append(",".join(dup))  # the duplicate precedes the real row and has fewer trades
        if open_ms == 1740841200000:
            f[5], f[7], f[8], f[9], f[10] = "0.000", "0.00000", "0", "0.000", "0.00000"  # zero volume
        if open_ms == 1740859200000:
            f[2] = "90000.00"  # flash wick
        if open_ms == 1740877200000:
            f[3] = "86400.00"  # low above high and close: invalid OHLC
        out.append(",".join(f))
    assert len(out) == 744 - 2 + 1, len(out)
    return [header, *out]


def march_fixtures() -> dict[str, tuple[str, str]]:
    klines = _inject_march_anomalies(_read_raw_csv(f"klines/1h/BTCUSDT-1h-{MARCH}.zip"))
    mark = _read_raw_csv(f"markPriceKlines/1h/BTCUSDT-1h-{MARCH}.zip")
    funding = _read_raw_csv(f"fundingRate/BTCUSDT-fundingRate-{MARCH}.zip")
    assert len(mark) == 745 and len(funding) == 94, (len(mark), len(funding))
    text = lambda lines: "\n".join(lines) + "\n"  # noqa: E731
    return {
        f"BTCUSDT-1h-{MARCH}.zip": (f"BTCUSDT-1h-{MARCH}.csv", text(klines)),
        f"markPriceKlines/BTCUSDT-1h-{MARCH}.zip": (f"BTCUSDT-1h-{MARCH}.csv", text(mark)),
        f"BTCUSDT-fundingRate-{MARCH}.zip": (f"BTCUSDT-fundingRate-{MARCH}.csv", text(funding)),
    }


def build_zip(member: str, text: str) -> bytes:
    import io

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        info = zipfile.ZipInfo(member, date_time=ZIP_DATE)
        info.compress_type = zipfile.ZIP_DEFLATED
        info.external_attr = 0o644 << 16
        zf.writestr(info, text.encode("utf-8"))
    return buf.getvalue()


def main() -> None:
    fixtures = {**EMBEDDED, **march_fixtures()}
    for zip_name, (member, text) in fixtures.items():
        data = build_zip(member, text)
        target = HERE / zip_name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        digest = hashlib.sha256(data).hexdigest()
        target.with_name(f"{target.name}.CHECKSUM").write_text(f"{digest}  {target.name}\n")
        print(f"{zip_name}: {len(data)} bytes sha256 {digest}")


if __name__ == "__main__":
    main()
