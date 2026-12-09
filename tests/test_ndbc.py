import gzip
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from helpers import SETTINGS

from coastal_water_temp.adapters import ndbc

FIX = Path(__file__).parent / "fixtures"
REALTIME = (FIX / "ndbc_realtime_44007.txt").read_text()
YEARLY = (FIX / "ndbc_yearly_44007_2024.txt").read_text()


def resp(status=200, text="", content=b""):
    return SimpleNamespace(status_code=status, text=text, content=content)


def utc(*a):
    return datetime(*a, tzinfo=UTC)


def test_latest_returns_newest_valid_reading_in_fahrenheit():
    t, f = ndbc.latest("44007", SETTINGS, get=lambda url: resp(text=REALTIME))
    assert t == utc(2026, 11, 9, 20, 40)
    assert f == pytest.approx(11.5 * 9 / 5 + 32)


def test_latest_skips_mm_rows():
    head = REALTIME.splitlines()[:2]
    mm = "2026 11 09 21 00 270 1.0 2.0 0.6 MM 4.7 133 1003.7 11.6 MM 7.4 MM MM MM"
    text = "\n".join(head + [mm, REALTIME.splitlines()[2]])
    t, _ = ndbc.latest("44007", SETTINGS, get=lambda url: resp(text=text))
    assert t == utc(2026, 11, 9, 20, 40)


def test_latest_none_when_no_valid_reading_or_no_file():
    head = "\n".join(REALTIME.splitlines()[:2])
    assert ndbc.latest("x", SETTINGS, get=lambda url: resp(text=head)) is None
    assert ndbc.latest("44005", SETTINGS, get=lambda url: resp(status=404)) is None


def test_latest_raises_on_failure():
    with pytest.raises(RuntimeError):
        ndbc.latest("44007", SETTINGS, get=lambda url: resp(status=500))


def test_hourly_history_counts_hours_with_a_valid_reading():
    gz = gzip.compress(YEARLY.encode())
    out = ndbc.hourly_history("44007", 2024, SETTINGS, get=lambda url: resp(content=gz))
    # Jan 1 00h (six readings of 5.6 C) and Jul 15 12h; the two 999.0 rows on Jan 2 are dropped.
    assert [h for h, _ in out] == [utc(2024, 1, 1, 0), utc(2024, 7, 15, 12)]
    assert out[0][1] == pytest.approx(5.6 * 9 / 5 + 32)
    assert out[1][1] == pytest.approx((17.4 * 3 + 17.3 * 3) / 6 * 9 / 5 + 32)


def test_hourly_history_missing_file_is_empty_and_failure_raises():
    assert ndbc.hourly_history("44005", 2013, SETTINGS, get=lambda url: resp(status=404)) == []
    with pytest.raises(RuntimeError):
        ndbc.hourly_history("44007", 2024, SETTINGS, get=lambda url: resp(status=503))


def test_old_layouts_parse(tmp_path):
    # 1979: no '#', no units line, 2-digit year, no minute column; 3-hourly rows; WTMP 06.9
    r = list(ndbc.parse((FIX / "ndbc_yearly_44005_1979.txt").read_text()))
    assert r[0] == (utc(1979, 1, 1, 0), 6.9) and len(r) == 5
    # 1999: 4-digit year, no minute column; the first row has WTMP 999.0 and is dropped
    r = list(ndbc.parse((FIX / "ndbc_yearly_44005_1999.txt").read_text()))
    assert r[0] == (utc(1999, 1, 1, 1), 5.6)
    r = list(ndbc.parse((FIX / "ndbc_yearly_44005_2004.txt").read_text()))
    assert r[0] == (utc(2004, 1, 1, 0), 6.8) and len(r) == 3


def test_hourly_history_cache_is_reused(tmp_path):
    gz = gzip.compress(YEARLY.encode())
    calls = []

    def get(url):
        calls.append(url)
        return resp(content=gz)

    a = ndbc.hourly_history("44007", 2024, SETTINGS, get=get, cache_dir=tmp_path)
    b = ndbc.hourly_history("44007", 2024, SETTINGS, get=get, cache_dir=tmp_path)
    assert a == b and len(calls) == 1
    ndbc.hourly_history("44005", 2013, SETTINGS, get=lambda u: resp(status=404), cache_dir=tmp_path)
    assert not (tmp_path / "ndbc_44005_2013.txt.gz").exists()


def test_unsupported_format_raises():
    with pytest.raises(ValueError):
        list(ndbc.parse("FOO BAR\n1 2\n"))


@pytest.mark.parametrize("status", [403, 429])
def test_blocked_status_raises_blocked_error(status):
    from coastal_water_temp.adapters.errors import BlockedError

    with pytest.raises(BlockedError):
        ndbc.latest("44007", SETTINGS, get=lambda url: resp(status=status))
    with pytest.raises(BlockedError):
        ndbc.hourly_history("44007", 2024, SETTINGS, get=lambda url: resp(status=status))


def test_air_temp_and_wind_come_from_the_same_file_in_the_right_units():
    text = "#YY  MM DD hh mm WSPD ATMP WTMP\n2024 01 01 00 00 2.0 10.0 5.0\n2024 01 01 00 10 4.0 20.0 5.0\n"
    gz = gzip.compress(text.encode())
    air = ndbc.hourly_history("44007", 2024, SETTINGS, get=lambda url: resp(content=gz), feature="air_temp")
    wind = ndbc.hourly_history("44007", 2024, SETTINGS, get=lambda url: resp(content=gz), feature="wind")
    assert air == [(utc(2024, 1, 1, 0), pytest.approx(15.0 * 9 / 5 + 32))]
    assert wind == [(utc(2024, 1, 1, 0), pytest.approx(3.0 * 1.944))]


def test_missing_markers_are_per_column():
    text = "#YY  MM DD hh mm WSPD ATMP WTMP\n2024 01 01 00 00 99.0 999.0 5.0\n2024 01 01 01 00 4.0 3.0 999.0\n"
    wind = list(ndbc.parse(text, "WSPD", 99.0))
    assert [v for _, v in wind] == [4.0]
    assert [v for _, v in ndbc.parse(text, "ATMP", 999.0)] == [3.0]
    assert [v for _, v in ndbc.parse(text)] == [5.0]


def test_realtime_hourly_gives_every_feature_from_one_request():
    text = "#YY  MM DD hh mm WSPD ATMP WTMP\n#yr  mo dy hr mn m/s degC degC\n2026 11 09 02 30 4.0 MM 10.0\n2026 11 09 02 00 2.0 5.0 10.0\n"
    calls = []
    out = ndbc.realtime_hourly("44007", SETTINGS, get=lambda url: calls.append(url) or resp(text=text))
    assert len(calls) == 1
    assert out["wind"] == [(utc(2026, 11, 9, 2), pytest.approx(3.0 * 1.944))]
    assert out["air_temp"] == [(utc(2026, 11, 9, 2), pytest.approx(5.0 * 9 / 5 + 32))]
    assert out["water_temp"] == [(utc(2026, 11, 9, 2), pytest.approx(50.0))]


def test_realtime_hourly_no_file_is_empty_and_failure_raises():
    assert ndbc.realtime_hourly("44005", SETTINGS, get=lambda url: resp(status=404)) == {}
    with pytest.raises(RuntimeError):
        ndbc.realtime_hourly("44007", SETTINGS, get=lambda url: resp(status=500))


def test_realtime_url_uses_capitals_and_history_url_uses_lowercase():
    assert ndbc.realtime_url("BUZM3", SETTINGS).endswith("/data/realtime2/BUZM3.txt")
    assert ndbc.realtime_url("buzm3", SETTINGS).endswith("/data/realtime2/BUZM3.txt")
    assert ndbc.history_url("BUZM3", 2020, SETTINGS).endswith("/data/historical/stdmet/buzm3h2020.txt.gz")
    assert ndbc.realtime_url("44013", SETTINGS).endswith("/data/realtime2/44013.txt")
    assert ndbc.history_url("44013", 2020, SETTINGS).endswith("/data/historical/stdmet/44013h2020.txt.gz")


def test_the_adapter_asks_for_the_right_file_names_for_a_lettered_station():
    seen = []
    ndbc.hourly_history("BUZM3", 2020, SETTINGS, get=lambda url: seen.append(url) or resp(status=404))
    ndbc.latest("BUZM3", SETTINGS, get=lambda url: seen.append(url) or resp(status=404))
    ndbc.realtime_hourly("BUZM3", SETTINGS, get=lambda url: seen.append(url) or resp(status=404))
    assert [u.rsplit("/", 1)[1] for u in seen] == ["buzm3h2020.txt.gz", "BUZM3.txt", "BUZM3.txt"]
