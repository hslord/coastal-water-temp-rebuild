from datetime import date, timedelta

import pytest
from helpers import ROOT, SETTINGS

from coastal_water_temp import daily, trends
from coastal_water_temp.daily import DailyRow
from coastal_water_temp.regions import load_region


def test_t_critical_matches_the_published_values():
    assert trends.t_critical(24, 0.95) == pytest.approx(2.064, abs=0.002)
    assert trends.t_critical(10, 0.95) == pytest.approx(2.228, abs=0.005)
    assert trends.t_critical(60, 0.95) == pytest.approx(2.000, abs=0.002)


def test_trend_of_a_perfect_line_is_its_slope_per_decade_with_no_spread():
    slope, half = trends.trend([(2000 + i, 50 + 0.1 * i) for i in range(10)], 0.95)
    assert slope == pytest.approx(1.0) and half == pytest.approx(0, abs=1e-9)


def test_trend_range_widens_with_noise_and_a_flat_noisy_line_includes_zero():
    noisy = [(2000 + i, 50 + (1 if i % 2 else -1)) for i in range(10)]
    slope, half = trends.trend(noisy, 0.95)
    assert abs(slope) < half


def _days(first, last, value):
    return {first + timedelta(days=i): value for i in range((last - first).days + 1)}


def test_yearly_averages_need_enough_days_in_the_year():
    values = {**_days(date(2020, 1, 1), date(2020, 12, 31), 10.0), **_days(date(2021, 1, 1), date(2021, 6, 1), 99.0)}
    assert trends.yearly_averages(values, {2020, 2021}, 0.8) == {2020: 10.0}  # 2021 has 152 of 365 days
    assert trends.yearly_averages(values, {2021}, 0.8) == {}


def test_last_complete_year_is_the_year_before_unless_the_data_reaches_december_31():
    assert trends.last_complete_year(date(2026, 12, 20)) == 2025
    assert trends.last_complete_year(date(2026, 12, 31)) == 2026


def _rows(station, first_year, last_year, value_for_year, high=None):
    out, d = [], date(first_year, 1, 1)
    while d.year <= last_year:
        v = value_for_year(d.year)
        out.append(DailyRow(station, d, 24, v, v, v if high is None else high(d.year)))
        d += timedelta(days=1)
    return out


def test_region_trends_rank_stations_by_change_and_skip_short_records(tmp_path):
    region = load_region(ROOT / "config" / "regions" / "northern-atlantic-coast.toml", SETTINGS)
    rows = (_rows("8447930", 2000, 2025, lambda y: 50 + 0.2 * (y - 2000))      # +2.0 per decade
            + _rows("8410140", 2000, 2025, lambda y: 50 + 0.05 * (y - 2000))   # +0.5 per decade
            + _rows("8461490", 2015, 2025, lambda y: 50.0)                     # too few years in the window
            + _rows("8418150", 2026, 2026, lambda y: 60.0)[:20])               # a partial current year only
    daily.write_daily(daily.daily_path(tmp_path, region.id, "water_temp"), rows)
    out = trends.region_trends(tmp_path, region, SETTINGS)
    plot = out["plots"][0]
    assert plot["key"] == "water_temp" and out["start"] == 2000 and out["end"] == 2025
    assert [r["id"] for r in plot["rows"]] == ["8447930", "8410140"]
    assert plot["rows"][0]["slope"] == pytest.approx(2.0) and plot["rows"][0]["years"] == 26
    assert out["plots"][1]["key"] == "water_level" and out["plots"][1]["rows"] == []


def test_the_tide_plot_uses_the_daily_highest_value(tmp_path):
    region = load_region(ROOT / "config" / "regions" / "northern-atlantic-coast.toml", SETTINGS)
    daily.write_daily(daily.daily_path(tmp_path, region.id, "water_level"),
                      _rows("8447930", 2000, 2025, lambda y: 0.0, high=lambda y: 5 + 0.02 * (y - 2000)))
    row = trends.region_trends(tmp_path, region, SETTINGS)["plots"][1]["rows"][0]
    assert row["slope"] == pytest.approx(0.2)
