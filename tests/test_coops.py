from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from helpers import SETTINGS

from coastal_water_temp.adapters import coops
from coastal_water_temp.adapters.errors import BlockedError

FIX = Path(__file__).parent / "fixtures"
LATEST = (FIX / "coops_latest_8447930.json").read_text()
HOURLY = (FIX / "coops_hourly_8447930_2024.json").read_text()
NO_DATA = (FIX / "coops_nodata.json").read_text()


def resp(text="", status=200):
    return SimpleNamespace(status_code=status, text=text)


def utc(*a):
    return datetime(*a, tzinfo=UTC)


def test_latest_returns_time_and_fahrenheit():
    assert coops.latest("8447930", SETTINGS, get=lambda p: resp(LATEST)) == (utc(2026, 11, 9, 21, 48), 57.2)


def test_latest_none_for_no_data_answer_and_blank_value():
    assert coops.latest("8447435", SETTINGS, get=lambda p: resp(NO_DATA)) is None
    blank = '{"metadata":{},"data":[{"t":"2026-11-09 21:48","v":"","f":"1,1,1"}]}'
    assert coops.latest("x", SETTINGS, get=lambda p: resp(blank)) is None


def test_hourly_history_drops_blank_values():
    out = coops.hourly_history("8447930", 2024, SETTINGS, get=lambda p: resp(HOURLY))
    assert [h for h, _ in out] == [
        utc(2024, 1, 1, 0), utc(2024, 1, 1, 1), utc(2024, 1, 1, 2), utc(2024, 3, 10, 11), utc(2024, 3, 10, 13),
    ]
    assert out[0][1] == 44.4


def test_hourly_history_requests_the_full_year_hourly():
    seen = {}
    coops.hourly_history("8447930", 2024, SETTINGS, get=lambda p: seen.update(p) or resp(HOURLY))
    assert seen == {"station": "8447930", "interval": "h", "begin_date": "20240101", "end_date": "20241231"}


def test_hourly_history_no_data_year_is_empty():
    assert coops.hourly_history("8447930", 1994, SETTINGS, get=lambda p: resp(NO_DATA)) == []


@pytest.mark.parametrize("status", [403, 429])
def test_blocked_stops_with_blocked_error(status):
    with pytest.raises(BlockedError):
        coops.latest("8447930", SETTINGS, get=lambda p: resp("{}", status))


def test_other_failures_raise():
    with pytest.raises(RuntimeError):
        coops.latest("8447930", SETTINGS, get=lambda p: resp("", 500))
    with pytest.raises(RuntimeError):
        coops.latest("8447930", SETTINGS, get=lambda p: resp('{"error":{"message":"Something else"}}'))


def test_cache_is_reused_so_a_rerun_makes_no_request(tmp_path):
    calls = []

    def get(p):
        calls.append(p)
        return resp(HOURLY)

    a = coops.hourly_history("8447930", 2024, SETTINGS, get=get, cache_dir=tmp_path)
    b = coops.hourly_history("8447930", 2024, SETTINGS, get=get, cache_dir=tmp_path)
    assert a == b and len(calls) == 1


def test_no_data_answer_is_not_cached(tmp_path):
    coops.hourly_history("8447930", 1994, SETTINGS, get=lambda p: resp(NO_DATA), cache_dir=tmp_path)
    assert list(tmp_path.iterdir()) == []


def feature_body(field_rows):
    return '{"metadata":{},"data":[' + ",".join(field_rows) + "]}"


WIND = feature_body([
    '{"t":"2024-01-01 00:00","s":"7.8","d":"270","dr":"W","g":"9.7","f":"0,0"}',
    '{"t":"2024-01-01 01:00","s":"","d":"","dr":"","g":"","f":"1,1"}',
])
WATER_LEVEL = feature_body(['{"t":"2024-01-01 00:00","v":"2.31","s":"0.01","f":"0,0,0,0"}'])
ANY = feature_body(['{"t":"2024-01-01 00:00","v":"1.0","s":"1.0"}'])
AIR = feature_body(['{"t":"2024-01-01 00:00","v":"31.5","f":"0,0,0"}'])


def test_wind_reads_steady_speed_not_gust():
    assert coops.hourly_history("8449130", 2024, SETTINGS, get=lambda p: resp(WIND), feature="wind") == [(utc(2024, 1, 1, 0), 7.8)]


def test_each_feature_requests_its_product():
    seen = {}
    for feature, product in [("air_temp", "air_temperature"), ("wind", "wind"), ("water_level", "hourly_height")]:
        coops.hourly_history("8449130", 2024, SETTINGS, get=lambda p: seen.update(p) or resp(ANY), feature=feature)
        assert seen["product"] == product
        seen.clear()


def test_water_level_has_datum_and_no_interval():
    seen = {}
    coops.hourly_history("8449130", 2024, SETTINGS, get=lambda p: seen.update(p) or resp(WATER_LEVEL), feature="water_level")
    assert seen["datum"] == "MLLW" and "interval" not in seen


def test_cache_has_one_folder_per_feature(tmp_path):
    coops.hourly_history("8449130", 2024, SETTINGS, get=lambda p: resp(WIND), cache_dir=tmp_path, feature="wind")
    coops.hourly_history("8449130", 2024, SETTINGS, get=lambda p: resp(AIR), cache_dir=tmp_path, feature="air_temp")
    assert (tmp_path / "wind" / "co_wind_8449130_2024.json").exists()
    assert (tmp_path / "air_temp" / "co_air_temp_8449130_2024.json").exists()


def test_hourly_range_requests_the_dates_and_reads_the_field():
    from datetime import date
    seen = {}
    out = coops.hourly_range("8449130", date(2026, 11, 1), date(2026, 11, 9), SETTINGS,
                             "wind", get=lambda p: seen.update(p) or resp(WIND))
    assert seen["begin_date"] == "20261101" and seen["end_date"] == "20261109" and seen["product"] == "wind"
    assert out == [(utc(2024, 1, 1, 0), 7.8)]


def test_6_minute_water_level_keeps_only_the_reading_at_minute_00_and_splits_at_31_days():
    from datetime import date
    body = feature_body([
        '{"t":"2026-10-01 00:00","v":"1.5","s":"0","f":"0","q":"p"}',
        '{"t":"2026-10-01 00:06","v":"1.6","s":"0","f":"0","q":"p"}',
        '{"t":"2026-10-01 01:00","v":"","s":"","f":"1","q":"p"}',
    ])
    calls = []
    out = coops.water_level_6min("8449130", date(2026, 10, 1), date(2026, 11, 15), SETTINGS,
                                 get=lambda p: calls.append(p) or resp(body))
    assert [(c["begin_date"], c["end_date"]) for c in calls] == [("20261001", "20261031"), ("20261101", "20261115")]
    assert calls[0]["product"] == "water_level" and calls[0]["datum"] == "MLLW" and "interval" not in calls[0]
    assert out == [(utc(2026, 10, 1, 0), 1.5)]


def test_hourly_range_longer_than_365_days_is_split_into_requests():
    from datetime import date
    calls = []
    coops.hourly_range("8449130", date(2025, 1, 1), date(2026, 11, 9), SETTINGS, "wind",
                       get=lambda p: calls.append((p["begin_date"], p["end_date"])) or resp(WIND))
    assert calls == [("20250101", "20251231"), ("20260101", "20261109")]
