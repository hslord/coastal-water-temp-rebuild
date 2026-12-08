import json
from datetime import date

from helpers import ROOT, SETTINGS

from coastal_water_temp import daily, hourly, hourly_stats
from coastal_water_temp.daily import DailyRow
from coastal_water_temp.regions import load_region


def year_values(fill=None, **at):
    """An 8760-hour year with `fill` everywhere and given values at hour indexes (at={"h123": 5.0})."""
    v = [fill] * hourly.HOURS
    for k, x in at.items():
        v[int(k[1:])] = x
    return v


def test_each_hour_pools_the_same_hour_of_the_day_over_nearby_days_and_years():
    # one value of the same hour on each of 3 days (the day itself and one either side) for 10 years
    arrays = {2000 + k: year_values(**{"h" + str(24 * 10 + 5): float(k), "h" + str(24 * 11 + 5): float(k) + 10, "h" + str(24 * 9 + 5): float(k) + 20}) for k in range(10)}
    out = hourly_stats.compute(arrays, pool_days=1, min_values=30)
    i = 24 * 10 + 5
    assert out["min"][i] == 0.0 and out["max"][i] == 29.0
    assert out["avg"][i] == 14.5 and out["p25"][i] == 7.25 and out["p75"][i] == 21.75  # of 0..9, 10..19, 20..29
    assert out["avg"][i + 1] is None                      # a different hour of the day has nothing
    assert out["avg"][24 * 12 + 5] is None                # two days away is outside a pool of 1 day either side


def test_an_hour_with_too_few_values_has_no_statistics():
    arrays = {2000 + k: year_values(h100=float(k)) for k in range(10)}
    assert hourly_stats.compute(arrays, 0, 30)["avg"][100] is None
    assert hourly_stats.compute(arrays, 0, 10)["avg"][100] == 4.5


def test_pooling_wraps_around_the_year_end():
    arrays = {2000 + k: year_values(h5=float(k)) for k in range(5)}  # Jan 1, 05:00
    out = hourly_stats.compute(arrays, pool_days=1, min_values=1)
    last_day_5am = 364 * 24 + 5
    assert out["avg"][last_day_5am] == 2.0  # Dec 31 pools the next day, which is Jan 1 of the same years


def test_refresh_uses_screened_values_writes_the_file_and_is_skipped_until_a_new_year(tmp_path):
    region = load_region(ROOT / "config" / "regions" / "northern-atlantic-coast.toml", SETTINGS)
    data = tmp_path / "data"
    # daily rows so the day medians exist: a low of 68 and a high of 72 on 1 June for 10 years
    rows = [DailyRow("8447930", date(2010 + k, 6, 1), 24, 70.0, 68.0, 72.0) for k in range(10)]
    daily.write_daily(daily.daily_path(data, region.id, "water_temp"), rows)
    june1 = (31 + 28 + 31 + 30 + 31) * 24 + 12
    for k in range(10):
        year = 2010 + k
        values = year_values(**{"h" + str(june1): 70.0})
        if k == 5:
            values[june1] = 28.9      # a bad reading: well below the day's median low
        hourly.write_hourly(hourly.hourly_path(data, region.id, "8447930", "water_temp", year), year, values)
    import dataclasses
    settings = dataclasses.replace(SETTINGS, hourly_stats_min_values=5)
    assert hourly_stats.refresh(data, region, settings, 2019) == 1
    got = json.loads(hourly_stats.stats_path(data, region.id, "8447930", "water_temp").read_text())
    assert got["endYear"] == 2019 and got["years"] == [2010, 2019]
    assert got["min"][june1] == 70.0 and got["avg"][june1] == 70.0  # the 28.9 was left out; 9 values remain
    assert hourly_stats.refresh(data, region, settings, 2019) == 0   # already calculated through 2019
    assert hourly_stats.refresh(data, region, settings, 2020) == 1   # a new completed year: calculated again


def test_years_after_the_end_year_are_not_used(tmp_path):
    region = load_region(ROOT / "config" / "regions" / "northern-atlantic-coast.toml", SETTINGS)
    data = tmp_path / "data"
    for year in (2018, 2019, 2026):
        hourly.write_hourly(hourly.hourly_path(data, region.id, "8447930", "wind", year), year, year_values(h50=float(year)))
    import dataclasses
    hourly_stats.refresh(data, region, dataclasses.replace(SETTINGS, hourly_stats_min_values=1), 2019)
    got = json.loads(hourly_stats.stats_path(data, region.id, "8447930", "wind").read_text())
    assert got["years"] == [2018, 2019] and got["max"][50] == 2019.0
