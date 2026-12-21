from dataclasses import replace
from datetime import date, timedelta

from helpers import ROOT, SETTINGS

from coastal_water_temp import daily, glance
from coastal_water_temp.daily import DailyRow
from coastal_water_temp.regions import load_region

END = date(2026, 12, 8)


def at(coverage):
    return replace(SETTINGS, glance_min_coverage=coverage)


def _values(first, last, value):
    return {first + timedelta(days=i): value for i in range((last - first).days + 1)}


def test_station_glance_compares_the_last_365_days_with_the_3650_days_before():
    recent_first = END - timedelta(days=364)
    values = {**_values(recent_first, END, 12.0), **_values(recent_first - timedelta(days=3650), recent_first - timedelta(days=1), 10.0)}
    assert glance.station_glance(values, END, at(0.8)) == {"recent": 12.0, "baseline": 10.0, "diff": 2.0, "coverage": 1.0}


def test_days_outside_the_two_windows_are_ignored():
    recent_first = END - timedelta(days=364)
    values = {**_values(recent_first, END, 12.0), **_values(recent_first - timedelta(days=3650), recent_first - timedelta(days=1), 10.0),
              recent_first - timedelta(days=3651): 99.0, END + timedelta(days=1): 99.0}
    assert glance.station_glance(values, END, at(0.8))["baseline"] == 10.0


def test_a_window_with_too_little_data_gives_nothing():
    recent_first = END - timedelta(days=364)
    baseline = _values(recent_first - timedelta(days=3650), recent_first - timedelta(days=1), 10.0)
    assert glance.station_glance({**_values(END - timedelta(days=100), END, 12.0), **baseline}, END, at(0.8)) is None  # 101 of 365 days
    assert glance.station_glance(_values(recent_first, END, 12.0), END, at(0.8)) is None  # no baseline


def test_coverage_exactly_at_the_minimum_counts():
    recent_first = END - timedelta(days=364)
    baseline = _values(recent_first - timedelta(days=3650), recent_first - timedelta(days=1), 10.0)
    recent = _values(END - timedelta(days=291), END, 12.0)  # 292 days = 80% of 365
    assert glance.station_glance({**recent, **baseline}, END, at(0.8))["recent"] == 12.0


def _rows(station, feature_value, high=None):
    first = END - timedelta(days=364 + 3650)
    return [DailyRow(station, first + timedelta(days=i), 24, feature_value(first + timedelta(days=i)), 0.0,
                     high if high is not None else feature_value(first + timedelta(days=i)))
            for i in range(364 + 3650 + 1)]


def test_region_glance_averages_each_stations_difference_and_skips_stale_stations(tmp_path):
    region = load_region(ROOT / "config" / "regions" / "northern-atlantic-coast.toml", SETTINGS)
    recent_first = END - timedelta(days=364)
    step = lambda up: (lambda d: 10.0 + (up if d >= recent_first else 0.0))
    stale = [r for r in _rows("44005", step(5.0)) if r.date < date(2024, 1, 1)]
    daily.write_daily(daily.daily_path(tmp_path, region.id, "water_temp"),
                      _rows("8447930", step(2.0)) + _rows("8410140", step(4.0)) + stale)
    out = glance.region_glance(tmp_path, region, SETTINGS)
    assert out["asOf"] == {"water_temp": END.isoformat()}
    assert out["stations"]["8447930"]["water_temp"]["diff"] == 2.0
    assert "44005" not in out["stations"]  # stopped reporting: no data in the recent year
    assert out["region"]["water_temp"] == {"recent": 13.0, "baseline": 10.0, "diff": 3.0, "n": 2, "partial": 0, "of": 3}
    assert "wind" not in out["region"]


def test_water_level_uses_the_daily_highest_value(tmp_path):
    region = load_region(ROOT / "config" / "regions" / "northern-atlantic-coast.toml", SETTINGS)
    daily.write_daily(daily.daily_path(tmp_path, region.id, "water_level"), _rows("8447930", lambda d: 1.0, high=7.0))
    assert glance.region_glance(tmp_path, region, SETTINGS)["region"]["water_level"]["recent"] == 7.0


def test_partial_coverage_is_kept_with_its_share_and_counted_in_the_region(tmp_path):
    recent_first = END - timedelta(days=364)
    baseline = _values(recent_first - timedelta(days=3650), recent_first - timedelta(days=1), 10.0)
    values = {**_values(END - timedelta(days=265), END, 12.0), **baseline}  # 266 of 365 days = 73%
    g = glance.station_glance(values, END, SETTINGS)
    assert g["coverage"] == 0.73 and g["diff"] == 2.0
    assert glance.station_glance({**_values(END - timedelta(days=229), END, 12.0), **baseline}, END, at(0.7)) is None  # 230 days = 63%


def test_year_glances_end_each_year_on_its_last_day_with_data():
    start = date(2014, 1, 1)
    values = {**_values(start, date(2024, 12, 31), 10.0), **_values(date(2025, 1, 1), date(2025, 6, 30), 12.0)}
    out = glance.year_glances(values, at(0.7))
    assert out["2025"]["end"] == "2025-06-30" and out["2025"]["recent"] < 12.0 and out["2025"]["diff"] > 0
    assert out["2024"] == {"recent": 10.0, "baseline": 10.0, "diff": 0.0, "coverage": 1.0, "end": "2024-12-31"}
    assert "2014" not in out  # no baseline before it
