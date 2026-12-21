"""Tests for static/trend_logic.js, run with macOS's JavaScript runtime (osascript); skipped where it is not available."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest
from helpers import SETTINGS as APP_SETTINGS

LOGIC = Path(__file__).parent.parent / "src" / "coastal_water_temp" / "static" / "trend_logic.js"
pytestmark = pytest.mark.skipif(shutil.which("osascript") is None, reason="needs osascript (macOS) to run JavaScript")

RULES = {"minYearsTypical": APP_SETTINGS.chart["min_years_typical"], "minYearsTrend": APP_SETTINGS.chart["min_years_trend"]}
SETTINGS = {"year": 2026, "compareYear": None, "fromYear": None, "toYear": None, "anomaly": False}


def run_js(expression):
    """Evaluate a JavaScript expression with TrendLogic loaded; returns the JSON-decoded result."""
    script = (f'ObjC.import("Foundation");\n'
              f'function run() {{\n'
              f'  eval($.NSString.stringWithContentsOfFileEncodingError($({json.dumps(str(LOGIC))}), $.NSUTF8StringEncoding, null).js);\n'
              f'  TrendLogic.configure({json.dumps(RULES)});\n'
              f'  return JSON.stringify({expression});\n}}\n')
    out = subprocess.run(["osascript", "-l", "JavaScript", "-e", script], capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def chart(stats, **override):
    return run_js(f"TrendLogic.chart({json.dumps(stats)}, {json.dumps({**SETTINGS, **override})})")


def flat(value, days=365):
    return [value] * days


def make_stats(years):
    """years: {year: (low, mean, high)} -> stats with a constant value on every day."""
    return {name: {str(y): flat(float(v[i])) for y, v in years.items()} for i, name in ((0, "min"), (1, "mean"), (2, "max"))}


# means 3, 4, 5, 6, 7 (average 5; middle half 4 to 6), lows 0 to 3, highs 8 to 12; 2026 is the selected year
STATS = make_stats({2020: (1, 5, 9), 2021: (0, 4, 12), 2022: (2, 6, 8), 2023: (1, 3, 10), 2024: (3, 7, 11), 2026: (3, 8, 10)})


def test_selected_year_is_one_line_with_a_daily_low_to_high_ribbon():
    r = chart(STATS)
    assert [(l["series"], l["key"], l["label"]) for l in r["lines"]] == [("a", "mean", "2026 daily mean")]
    assert r["lines"][0]["values"][0] == 8.0
    assert len(r["ribbons"]) == 1 and r["ribbons"][0]["label"] == "2026 daily low to high"
    assert r["ribbons"][0]["low"][0] == 3.0 and r["ribbons"][0]["high"][0] == 10.0


def test_normal_typical_range_and_extremes_come_from_the_years_in_the_range():
    r = chart(STATS)  # all six years, including the selected one
    assert r["average"]["values"][100] == pytest.approx((5 + 4 + 6 + 3 + 7 + 8) / 6)
    assert r["typical"]["low"][100] == pytest.approx(4.25) and r["typical"]["high"][100] == pytest.approx(6.75)  # 25th and 75th percentile of 3,4,5,6,7,8
    assert r["extremes"]["low"][100] == 0.0 and r["extremes"]["high"][100] == 12.0
    assert r["extremes"]["label"] == "Lowest daily low to highest daily high, 2020-2026"
    assert r["average"]["label"] == "Normal (average, 2020-2026)"


def test_range_of_years_changes_the_normal_and_the_bands_not_the_selected_year():
    r = chart(STATS, fromYear=2020, toYear=2024)
    assert r["average"]["values"][0] == pytest.approx(5.0) and r["typical"]["low"][0] == pytest.approx(4.0) and r["typical"]["high"][0] == pytest.approx(6.0)
    assert r["extremes"]["label"].endswith("2020-2024") and r["lines"][0]["values"][0] == 8.0


def test_a_day_needs_three_years_for_a_typical_range():
    two = make_stats({2020: (1, 5, 9), 2021: (0, 4, 12), 2026: (3, 8, 10)})
    r = chart(two, fromYear=2020, toYear=2021)
    assert r["typical"]["low"][0] is None and r["average"]["values"][0] == 4.5 and r["extremes"]["high"][0] == 12.0


def test_difference_from_normal_subtracts_the_normal_from_everything():
    r = chart(STATS, fromYear=2020, toYear=2024, anomaly=True)  # normal 5.0
    assert r["anomaly"] is True
    assert r["lines"][0]["values"][0] == 3.0                       # 8 - 5
    assert r["ribbons"][0]["low"][0] == -2.0 and r["ribbons"][0]["high"][0] == 5.0
    assert r["average"]["values"][0] == 0.0
    assert r["typical"]["low"][0] == -1.0 and r["typical"]["high"][0] == 1.0
    assert r["extremes"]["low"][0] == -5.0 and r["extremes"]["high"][0] == 7.0


def test_difference_from_normal_with_no_years_in_range_falls_back_to_values_with_a_note():
    r = chart(STATS, fromYear=2030, toYear=2031, anomaly=True)
    assert r["anomaly"] is False and r["average"] is None and r["typical"] is None and r["extremes"] is None
    assert r["lines"][0]["values"][0] == 8.0 and len(r["notes"]) == 2


def test_compare_year_adds_a_second_line_and_ribbon_marked_as_series_b():
    r = chart(STATS, compareYear=2020)
    assert [(l["series"], l["label"]) for l in r["lines"]] == [("a", "2026 daily mean"), ("b", "2020 daily mean")]
    assert [x["series"] for x in r["ribbons"]] == ["a", "b"] and r["ribbons"][1]["high"][0] == 9.0


def test_selected_year_without_data_is_noted_and_has_no_line_but_the_bands_remain():
    r = chart(STATS, year=1999)
    assert r["lines"] == [] and r["ribbons"] == [] and "No data for 1999." in r["notes"]
    assert r["typical"] is not None and r["extremes"] is not None


def test_compare_year_without_data_is_noted():
    r = chart(STATS, compareYear=1999)
    assert len(r["lines"]) == 1 and "No data for 1999." in r["notes"]


def test_partial_year_says_how_far_it_goes_and_is_noted_when_gappy():
    partial = {name: {"2026": [1.0] * 10 + [None] * 100 + [2.0] * 100 + [None] * 155} for name in ("mean", "min", "max")}
    r = chart(partial)
    assert r["lines"][0]["label"] == "2026 daily mean (through Jul 29)"
    assert any(n.startswith("2026: data for 110 of the 210 days") for n in r["notes"])


def test_date_labels():
    assert run_js("[TrendLogic.dateLabel(0), TrendLogic.dateLabel(31), TrendLogic.dateLabel(59), TrendLogic.dateLabel(364)]") == [
        "Jan 1", "Feb 1", "Mar 1", "Dec 31"]


def hourly_chart(stats, a, b, **override):
    day = override.pop("day", None)
    s = {**SETTINGS, **override}
    return run_js(f"TrendLogic.hourlyChart({json.dumps(stats)}, {json.dumps(a)}, {json.dumps(b)}, {json.dumps(s)}, {json.dumps(day)})")


def test_hourly_chart_has_one_line_per_year_over_the_bands_repeated_for_each_hour():
    a = [float(i) for i in range(8760)]
    r = hourly_chart(STATS, a, None)
    assert [(l["series"], l["key"], l["label"]) for l in r["lines"]] == [("a", "hourly", "2026 hourly")] and r["ribbons"] == []
    assert len(r["extremes"]["low"]) == 8760 and r["extremes"]["low"][0] == 0.0 and r["extremes"]["high"][8759] == 12.0
    assert r["average"]["values"][5000] == pytest.approx(r["average"]["values"][0])  # the same on every day of this flat data
    r2 = hourly_chart(STATS, a, a, compareYear=2024)
    assert [l["series"] for l in r2["lines"]] == ["a", "b"] and r2["lines"][1]["label"] == "2024 hourly"


def test_hourly_chart_notes_a_year_with_no_hourly_file():
    r = hourly_chart(STATS, None, None, compareYear=2024)
    assert r["lines"] == [] and r["notes"] == ["No hourly data for 2026.", "No hourly data for 2024."]


def test_hourly_bands_follow_the_local_day_index_when_one_is_given():
    stats = make_stats({y: (3, 7, 10) for y in (2022, 2023, 2024, 2026)})
    stats["min"]["2024"][0] = 1.0   # local Jan 1 has a lower low than the other days
    day = [-1] * 5 + [0] * 24 + [1] * 24 + [-1] * (8760 - 53)  # a stand-in for localHours(...).day
    r = hourly_chart(stats, None, None, day=day)
    low = r["extremes"]["low"]
    assert low[4] is None and low[5] == 1.0 and low[28] == 1.0 and low[29] == 3.0


def test_hourly_difference_from_normal_subtracts_the_days_normal_from_each_hour():
    stats = make_stats({y: (3, 5, 10) for y in (2022, 2023, 2024)})
    stats["mean"]["2026"] = flat(5.0); stats["min"]["2026"] = flat(3.0); stats["max"]["2026"] = flat(10.0)
    values = [5.0] * 8760
    values[10] = 9.0
    r = hourly_chart(stats, values, None, anomaly=True, fromYear=2022, toYear=2024)
    assert r["anomaly"] is True and r["lines"][0]["values"][10] == 4.0 and r["lines"][0]["values"][11] == 0.0
    assert r["average"]["values"][10] == 0.0


def test_auto_resolution_is_hourly_under_the_set_number_of_weeks_and_daily_otherwise():
    got = [run_js(f'TrendLogic.resolution("auto", {days}, 4)') for days in (3, 14, 27, 28, 365)]
    assert got == ["hourly", "hourly", "hourly", "daily", "daily"]
    assert run_js('[TrendLogic.resolution("daily", 3, 4), TrendLogic.resolution("hourly", 365, 4)]') == ["daily", "hourly"]


def test_view_for_a_span_from_a_start_date_is_moved_back_to_end_on_dec_31():
    assert run_js("TrendLogic.viewFor(14, 3, 1)") == {"start": 59, "end": 73}
    assert run_js("TrendLogic.viewFor(14, 12, 30)") == {"start": 351, "end": 365}
    assert run_js("TrendLogic.viewFor(365, 6, 1)") == {"start": 0, "end": 365}


def test_index_range_adds_a_day_of_margin_and_is_clamped():
    assert run_js("TrendLogic.indexRange({start: 10, end: 17}, 1, 365)") == [9, 18]
    assert run_js("TrendLogic.indexRange({start: 10, end: 17}, 24, 8760)") == [216, 432]
    assert run_js("TrendLogic.indexRange({start: 0, end: 365}, 24, 8760)") == [0, 8760]


def test_x_values_and_date_conversions_round_trip():
    assert run_js("TrendLogic.xValues(0, 2, 1)") == ["2001-01-01T00:00:00", "2001-01-02T00:00:00"]
    assert run_js("TrendLogic.xValues(25, 27, 24)") == ["2001-01-02T01:00:00", "2001-01-02T02:00:00"]
    assert run_js('TrendLogic.dayFromDate("2001-03-01T12:00:00.000")') == 59.5
    assert run_js('TrendLogic.dayFromDate("2001-03-01 12:00")') == 59.5
    assert run_js("TrendLogic.dateFromDay(59.5)") == "2001-03-01T12:00:00"
    assert run_js("TrendLogic.monthDay(59.7)") == {"month": 3, "day": 1}


# ---- local time in the hourly view

def local_hours(year, tz="America/New_York"):
    return run_js(f'TrendLogic.localHours({year}, {json.dumps(tz)})')


def test_local_hours_shift_the_stored_utc_hours_to_the_region_time_zone():
    lh = local_hours(2025)
    assert len(lh["x"]) == 8760
    # stored hours 0 to 4 are 19:00 to 23:00 on Dec 31 2024 local time: another year, left out
    assert lh["x"][:5] == [None] * 5 and lh["day"][:5] == [-1] * 5
    assert lh["x"][5] == "2001-01-01T00:00:00" and lh["day"][5] == 0   # 05:00 UTC is midnight in EST
    jul = 181 * 24 + 4  # July 1 04:00 UTC is midnight in EDT (UTC-4)
    assert lh["x"][jul] == "2001-07-01T00:00:00"
    assert lh["x"][8759] == "2001-12-31T18:00:00"  # the last stored hour; the next five local hours are in the next UTC year


def test_local_hours_follow_that_years_daylight_saving_dates():
    lh = local_hours(2025)
    i = (31 + 28 + 8) * 24 + 6  # March 9 2025, 06:00 UTC = 01:00 EST; the clocks jump to 3:00 an hour later
    assert lh["x"][i] == "2001-03-09T01:00:00" and lh["x"][i + 1] == "2001-03-09T03:00:00"  # 02:00 does not exist
    j = (304 + 1) * 24 + 5  # Nov 2 2025 05:00 UTC = 01:00 EDT, then 06:00 UTC = 01:00 EST again
    assert lh["x"][j] == "2001-11-02T01:00:00" and lh["x"][j + 1] == "2001-11-02T01:00:00"


# ---- hourly bands from the hourly statistics

def hstats(avg=5.0, p25=4.0, p75=6.0, lo=1.0, hi=12.0, years=(1990, 2025)):
    return {"years": list(years), "avg": [avg] * 8760, "p25": [p25] * 8760, "p75": [p75] * 8760, "min": [lo] * 8760, "max": [hi] * 8760}


def hourly_chart_with_stats(stats, a, b, h, **override):
    s = {**SETTINGS, **override}
    return run_js(f"TrendLogic.hourlyChart({json.dumps(stats)}, {json.dumps(a)}, {json.dumps(b)}, {json.dumps(s)}, null, {json.dumps(h)})")


def test_hourly_chart_uses_the_hourly_statistics_for_the_normal_and_bands_when_given():
    h = hstats()
    h["avg"][7] = 9.0
    r = hourly_chart_with_stats(STATS, [5.0] * 8760, None, h)
    assert r["average"]["values"][7] == 9.0 and r["average"]["label"] == "Normal (average for each hour, 1990-2025)"
    assert r["typical"]["low"][0] == 4.0 and r["extremes"]["high"][0] == 12.0
    assert r["extremes"]["years"] == [1990, 2025] and r["lines"][0]["values"][0] == 5.0


def test_hourly_difference_from_normal_uses_the_hours_own_normal():
    h = hstats()
    h["avg"][7] = 9.0
    values = [6.0] * 8760
    r = hourly_chart_with_stats(STATS, values, None, h, anomaly=True)
    assert r["lines"][0]["values"][0] == 1.0 and r["lines"][0]["values"][7] == -3.0
    assert r["average"]["values"][7] == 0.0 and r["typical"]["low"][0] == -1.0 and r["extremes"]["low"][0] == -4.0


def test_hours_with_no_statistics_have_no_bands_or_difference():
    h = hstats()
    h["avg"][3] = None
    r = hourly_chart_with_stats(STATS, [6.0] * 8760, None, h, anomaly=True)
    assert r["lines"][0]["values"][3] is None and r["lines"][0]["values"][4] == 1.0


def test_the_from_and_to_years_do_not_apply_to_the_hourly_statistics_and_the_page_says_so():
    r = hourly_chart_with_stats(STATS, [6.0] * 8760, None, hstats(), fromYear=2020, toYear=2022)
    assert any("use all years" in n for n in r["notes"])
    assert r["extremes"]["years"] == [1990, 2025]


# ---- by-year view

def by_year(stats, view=None, min_coverage=0.8, **override):
    view = view or {"start": 0, "end": 365}
    s = {**SETTINGS, **override}
    return run_js(f"TrendLogic.byYear({json.dumps(stats)}, {json.dumps(s)}, {json.dumps(view)}, {min_coverage})")


def ramp_stats(first=2000, last=2009):
    """Daily means equal to year - first, so the yearly values are 0, 1, 2, ..."""
    return make_stats({y: (y - first, y - first, y - first) for y in range(first, last + 1)})


def test_by_year_gives_one_average_per_year_over_the_visible_days():
    stats = {"mean": {"2020": [1.0] * 31 + [9.0] * 334, "2021": [3.0] * 31 + [9.0] * 334}, "min": {}, "max": {}}
    r = by_year(stats, {"start": 0, "end": 31})   # January only
    assert [(p["year"], p["value"], p["n"], p["full"]) for p in r["points"]] == [(2020, 1.0, 31, True), (2021, 3.0, 31, True)]
    assert r["windowDays"] == 31 and r["first"] == "Jan 1" and r["last"] == "Jan 31"
    assert by_year(stats)["points"][0]["value"] == pytest.approx((31 * 1.0 + 334 * 9.0) / 365)  # the whole year


def test_by_year_normal_typical_range_and_trend_from_the_years_that_count():
    r = by_year(ramp_stats())   # yearly values 0..9
    assert r["average"] == 4.5 and r["baseCount"] == 10 and r["baseYears"] == [2000, 2009]
    assert r["typical"]["low"] == pytest.approx(2.25) and r["typical"]["high"] == pytest.approx(6.75)
    t = r["trend"]
    assert t["perDecade"] == pytest.approx(10.0) and (t["firstYear"], t["lastYear"], t["count"]) == (2000, 2009, 10)
    assert t["y0"] == pytest.approx(0.0) and t["y1"] == pytest.approx(9.0)


def test_a_year_with_too_few_days_is_drawn_as_partial_and_left_out_of_the_normal_and_trend():
    stats = ramp_stats()
    stats["mean"]["2009"] = [9.0] * 150 + [None] * 215   # 41% of the year
    r = by_year(stats)
    last = r["points"][-1]
    assert (last["year"], last["full"], last["n"]) == (2009, False, 150) and last["value"] == 9.0
    assert r["baseCount"] == 9 and r["average"] == 4.0 and r["baseYears"] == [2000, 2008]
    stats["mean"]["2009"] = [9.0 if i % 2 == 0 else None for i in range(365)]   # every other day: 50% of the days, both ends present
    assert by_year(stats)["points"][-1]["full"] is False and by_year(stats, min_coverage=0.4)["points"][-1]["full"] is True


def test_by_year_trend_needs_eight_years_and_typical_range_three():
    assert by_year(ramp_stats(2000, 2006))["trend"] is None   # 7 years
    assert by_year(ramp_stats(2000, 2007))["trend"] is not None
    assert by_year(ramp_stats(2000, 2001))["typical"] is None


def test_the_range_of_years_limits_the_normal_and_trend_but_every_year_is_still_a_point():
    r = by_year(ramp_stats(), fromYear=2004, toYear=2009)
    assert len(r["points"]) == 10 and r["baseYears"] == [2004, 2009] and r["average"] == 6.5 and r["trend"] is None  # 6 years


def test_by_year_difference_from_normal_subtracts_the_average_from_points_band_and_trend():
    r = by_year(ramp_stats(), anomaly=True)
    assert r["anomaly"] is True and r["average"] == 0.0
    assert [p["value"] for p in r["points"]][:3] == [-4.5, -3.5, -2.5]
    assert r["typical"]["low"] == pytest.approx(-2.25) and r["trend"]["y0"] == pytest.approx(-4.5) and r["trend"]["y1"] == pytest.approx(4.5)
    assert r["trend"]["perDecade"] == pytest.approx(10.0)   # the slope does not change
    none = by_year(ramp_stats(), anomaly=True, fromYear=2030, toYear=2031)
    assert none["anomaly"] is False and none["average"] is None and none["notes"]


def test_a_year_that_stops_short_of_the_end_of_the_span_is_partial_even_with_enough_days():
    stats = ramp_stats()
    stats["mean"]["2009"] = [9.0] * 329 + [None] * 36        # 90% of the days, but nothing for the last 36: a year in progress
    last = by_year(stats)["points"][-1]
    assert (last["n"], last["full"]) == (329, False)
    stats["mean"]["2009"] = [9.0] * 100 + [None] * 36 + [9.0] * 229   # 90% of the days with a gap in the middle: counts
    assert by_year(stats)["points"][-1]["full"] is True
    stats["mean"]["2009"] = [None] * 40 + [9.0] * 325         # starts late in January: partial too
    assert by_year(stats)["points"][-1]["full"] is False


def test_a_short_span_allows_one_day_missing_at_each_end():
    stats = {"mean": {"2020": [None] + [5.0] * 5 + [None] + [5.0] * 358, "2021": [None, None] + [5.0] * 5}, "min": {}, "max": {}}
    r = by_year(stats, {"start": 0, "end": 7}, min_coverage=0.7)
    assert [p["full"] for p in r["points"]] == [True, False]   # 2020 misses only day 1 and day 7; 2021 starts two days late
