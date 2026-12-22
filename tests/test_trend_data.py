import json
from datetime import date, timedelta

from helpers import SETTINGS

from coastal_water_temp import daily, hourly, trend_data
from coastal_water_temp.daily import DailyRow
from coastal_water_temp.regions import load_region


def test_day_index_is_the_same_in_leap_and_normal_years_and_skips_feb_29():
    assert trend_data.day_index(date(2024, 1, 1)) == 0
    assert trend_data.day_index(date(2024, 3, 1)) == trend_data.day_index(date(2025, 3, 1)) == 59
    assert trend_data.day_index(date(2024, 12, 31)) == 364
    assert trend_data.day_index(date(2024, 2, 29)) is None


def test_station_years_has_365_values_per_year_with_none_for_missing_days():
    rows = [DailyRow("A", date(2024, 1, 1), 24, 1.234, 0.5, 2.0), DailyRow("A", date(2024, 2, 29), 24, 9.0, 9.0, 9.0),
            DailyRow("A", date(2025, 12, 31), 24, 5.0, 5.0, 5.0)]
    out = trend_data.station_years(rows)
    assert list(out) == [2024, 2025] and all(len(v) == 365 for v in out.values())
    assert out[2024][0] == 1.23 and out[2025][364] == 5.0
    assert sum(v is not None for v in out[2024]) == 1  # Feb 29 is left out


def test_write_trend_data_writes_one_file_per_station_and_feature_with_data(tmp_path):
    from helpers import ROOT
    region = load_region(ROOT / "config" / "regions" / "northern-atlantic-coast.toml", SETTINGS)
    data = tmp_path / "data"
    daily.write_daily(daily.daily_path(data, region.id, "wind"), [DailyRow("8447930", date(2024, 1, 2), 3, 7.5, 7.5, 7.5)])
    daily.write_daily(daily.daily_path(data, region.id, "water_temp"),
                      [DailyRow("8447930", date(2024, 1, 2), 3, 41.0, 41.0, 41.0), DailyRow("9999999", date(2024, 1, 2), 3, 1.0, 1.0, 1.0)])
    available = trend_data.write_trend_data(tmp_path / "site", data, region, SETTINGS)
    folder = tmp_path / "site" / "data" / region.id
    assert available == {"8447930": {"since": "2024-01", "features": ["water_temp", "wind"], "hourly": {}}} and sorted(p.name for p in folder.iterdir()) == ["8447930_water_temp.json", "8447930_wind.json"]  # 9999999 is not in the region
    wind = json.loads((folder / "8447930_wind.json").read_text())
    assert wind["unit"] == "knots" and wind["stats"]["mean"]["2024"][1] == 7.5


def test_station_years_can_give_the_daily_lowest_and_highest():
    rows = [DailyRow("A", date(2024, 1, 1), 24, 1.234, 0.5, 2.999)]
    assert trend_data.station_years(rows, "min")[2024][0] == 0.5
    assert trend_data.station_years(rows, "max")[2024][0] == 3.0
    assert trend_data.station_years(rows)[2024][0] == 1.23


def _outlier_region_and_data(tmp_path, features):
    from helpers import ROOT
    region = load_region(ROOT / "config" / "regions" / "northern-atlantic-coast.toml", SETTINGS)
    data = tmp_path / "data"
    rows = [DailyRow("8447930", date(2000 + k, 6, 1), 24, 70.0, 68.0, 72.0) for k in range(10)]
    rows.append(DailyRow("8447930", date(2012, 6, 1), 24, 70.0, 40.0, 100.0))  # the low and high are 28 and 30 from the medians
    for feature in features:
        daily.write_daily(daily.daily_path(data, region.id, feature), rows)
    return region, data


def _read(tmp_path, region, feature):
    return json.loads((tmp_path / "site" / "data" / region.id / f"8447930_{feature}.json").read_text())["stats"]


def test_each_feature_is_screened_with_its_own_gap(tmp_path):
    region, data = _outlier_region_and_data(tmp_path, ("water_temp", "wind"))
    trend_data.write_trend_data(tmp_path / "site", data, region, SETTINGS)
    i = trend_data.day_index(date(2012, 6, 1))
    water, wind = _read(tmp_path, region, "water_temp"), _read(tmp_path, region, "wind")
    assert SETTINGS.screening_daily_max_gap["water_temp"] == 15.0 and SETTINGS.screening_daily_max_gap["wind"] == 45.0
    assert water["min"]["2012"][i] is None and water["max"]["2012"][i] is None and water["mean"]["2012"][i] == 70.0  # gaps of 28 and 30 are over 15
    assert wind["min"]["2012"][i] == 40.0 and wind["max"]["2012"][i] == 100.0  # and under 45


def test_a_feature_without_a_gap_is_not_screened(tmp_path):
    import dataclasses
    region, data = _outlier_region_and_data(tmp_path, ("water_temp",))
    settings = dataclasses.replace(SETTINGS, screening_daily_max_gap={})
    trend_data.write_trend_data(tmp_path / "site", data, region, settings)
    i = trend_data.day_index(date(2012, 6, 1))
    water = _read(tmp_path, region, "water_temp")
    assert water["min"]["2012"][i] == 40.0 and water["max"]["2012"][i] == 100.0


def test_a_year_keeps_its_array_for_every_statistic_even_if_all_its_values_are_left_out():
    rows = [DailyRow("A", date(2024, 1, 1), 24, 1.0, 0.0, 2.0)]
    excluded = {("A", date(2024, 1, 1), "min")}
    out = trend_data.station_years(rows, "min", excluded)
    assert list(out) == [2024] and out[2024] == [None] * 365


def _hourly_setup(tmp_path):
    from helpers import ROOT
    region = load_region(ROOT / "config" / "regions" / "northern-atlantic-coast.toml", SETTINGS)
    data = tmp_path / "data"
    # ten years of daily rows with a low of 68 and a high of 72 on June 1
    rows = [DailyRow("8447930", date(2010 + k, 6, 1), 24, 70.0, 68.0, 72.0) for k in range(10)]
    daily.write_daily(daily.daily_path(data, region.id, "water_temp"), rows)
    return region, data


def test_every_hourly_file_is_copied_to_the_site_and_listed_by_year(tmp_path):
    region, data = _hourly_setup(tmp_path)
    for year in (2019, 2023, 2025):
        hourly.write_hourly(hourly.hourly_path(data, region.id, "8447930", "water_temp", year), year, [70.0] * hourly.HOURS)
    available = trend_data.write_trend_data(tmp_path / "site", data, region, SETTINGS)
    assert available["8447930"]["hourly"] == {"water_temp": [2019, 2023, 2025]}
    folder = tmp_path / "site" / "data" / region.id / "hourly"
    assert sorted(p.name for p in folder.iterdir()) == [f"8447930_water_temp_{y}.json" for y in (2019, 2023, 2025)]


def test_hourly_values_beyond_the_daily_low_or_high_by_the_gap_are_left_out_of_the_site_copy_only(tmp_path):
    region, data = _hourly_setup(tmp_path)
    values = [None] * hourly.HOURS
    june1 = trend_data.day_index(date(2025, 6, 1)) * 24
    values[june1] = 71.0           # inside the day's range
    values[june1 + 1] = 87.0       # 15 above the median daily high of 72: left out
    values[june1 + 2] = 52.9       # more than 15 below the median daily low of 68: left out
    values[june1 + 3] = 83.9       # 11.9 above: kept
    hourly.write_hourly(hourly.hourly_path(data, region.id, "8447930", "water_temp", 2025), 2025, values)
    trend_data.write_trend_data(tmp_path / "site", data, region, SETTINGS)
    site = json.loads((tmp_path / "site" / "data" / region.id / "hourly" / "8447930_water_temp_2025.json").read_text())["values"]
    assert site[june1:june1 + 4] == [71.0, None, None, 83.9]
    assert hourly.read_hourly(hourly.hourly_path(data, region.id, "8447930", "water_temp", 2025))[june1 + 1] == 87.0  # stored file unchanged


def test_a_single_bad_hour_between_good_ones_is_left_out_and_its_neighbours_are_kept():
    values = [50.0, 50.5, 28.9, 51.0, 51.5] + [None] * (hourly.HOURS - 5)
    out = trend_data.screen_hourly(values, "A", {}, None, 5.0)
    assert out[:5] == [50.0, 50.5, None, 51.0, 51.5]  # the neighbours also differ from their averages, but less
    assert values[2] == 28.9  # the input is not changed


def test_spike_rule_needs_both_neighbours_and_a_big_enough_difference():
    assert trend_data.screen_hourly([90.0, 50.0, 50.0, 50.0], "A", {}, None, 5.0)[0] == 90.0  # no hour before it
    assert trend_data.screen_hourly([50.0, 90.0, 50.0], "A", {}, None, 5.0)[1] is None
    assert trend_data.screen_hourly([50.0, 54.9, 50.0], "A", {}, None, 5.0)[1] == 54.9  # 4.9 from the neighbours' average
    assert trend_data.screen_hourly([50.0, 55.0, 50.0], "A", {}, None, 5.0)[1] is None  # exactly the gap is left out
    assert trend_data.screen_hourly([50.0, None, 90.0, 50.0], "A", {}, None, 5.0)[2] == 90.0  # a missing hour before it


def test_both_rules_can_be_off_and_values_pass_through():
    values = [50.0, 90.0, 50.0]
    assert trend_data.screen_hourly(values, "A", {}, None, None) == values


def test_hourly_statistics_are_copied_to_the_site_and_listed(tmp_path):
    region, data = _hourly_setup(tmp_path)
    stats = data / "hourly_stats" / region.id
    stats.mkdir(parents=True)
    (stats / "8447930_water_temp.json").write_text('{"endYear":2025,"years":[2010,2019],"avg":[]}')
    available = trend_data.write_trend_data(tmp_path / "site", data, region, SETTINGS)
    assert available["8447930"]["hourlyStats"] == ["water_temp"]
    assert (tmp_path / "site" / "data" / region.id / "hourly_stats" / "8447930_water_temp.json").read_text() == '{"endYear":2025,"years":[2010,2019],"avg":[]}'


def test_station_files_carry_the_at_a_glance_numbers_for_each_year(tmp_path):
    from helpers import ROOT
    region = load_region(ROOT / "config" / "regions" / "northern-atlantic-coast.toml", SETTINGS)
    first = date(2014, 1, 1)
    rows = [DailyRow("8447930", first + timedelta(days=i), 24, 10.0, 9.0, 11.0) for i in range((date(2024, 12, 31) - first).days + 1)]
    daily.write_daily(daily.daily_path(tmp_path / "data", region.id, "water_level"), rows)
    trend_data.write_trend_data(tmp_path / "site", tmp_path / "data", region, SETTINGS)
    payload = json.loads((tmp_path / "site" / "data" / region.id / "8447930_water_level.json").read_text())
    assert payload["glance"]["2024"]["recent"] == 11.0 and payload["glance"]["2024"]["end"] == "2024-12-31"  # the daily high, not the mean
