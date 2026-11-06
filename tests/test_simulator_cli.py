"""The local simulator CLI refuses input it cannot interpret (simulator/run.py)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from simulator import run

FIXTURE = Path(__file__).parent / "fixtures" / "simple_bos_plus.csv"


def _csv(path: Path, rows: list[str]) -> Path:
    path.write_text("datetime,open,high,low,close\n" + "\n".join(rows) + "\n", encoding="utf-8")
    return path


def test_a_csv_in_time_order_loads_with_a_utc_index(tmp_path: Path) -> None:
    df = run.load_csv(_csv(tmp_path / "ok.csv", ["2024-01-01 00:00,1,2,0.5,1.5", "2024-01-01 01:00,1.5,2,1,1.8"]))
    assert len(df) == 2 and str(df.index.tz) == "UTC"


@pytest.mark.parametrize(
    "rows",
    [
        ["2024-01-01 01:00,1,2,0.5,1.5", "2024-01-01 00:00,1.5,2,1,1.8"],  # newest first
        ["2024-01-01 00:00,1,2,0.5,1.5", "2024-01-01 00:00,1.5,2,1,1.8"],  # duplicated
    ],
)
def test_a_csv_out_of_time_order_is_refused(tmp_path: Path, rows: list[str]) -> None:
    with pytest.raises(ValueError, match="strictly increasing"):
        run.load_csv(_csv(tmp_path / "bad.csv", rows))


@pytest.mark.parametrize("flag", ["--left", "--right", "--min-bars", "--bars"])
def test_a_parameter_below_one_is_refused(
    flag: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = ["run.py", "--fixture", str(FIXTURE), "--output-dir", str(tmp_path), flag, "0"]
    monkeypatch.setattr(sys, "argv", argv)
    with pytest.raises(SystemExit) as exc:
        run.main()
    assert exc.value.code == 2 and f"{flag} must be at least 1" in capsys.readouterr().err
    assert not (tmp_path / "events.json").exists()
