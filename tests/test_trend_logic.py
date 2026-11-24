"""Tests for static/trend_logic.js, run with macOS's JavaScript runtime (osascript); skipped where it is not available."""
import json
import shutil
import subprocess
from pathlib import Path

import pandas as pd
import pytest

LOGIC = Path(__file__).parent.parent / "src" / "coastal_water_temp" / "static" / "trend_logic.js"
pytestmark = pytest.mark.skipif(shutil.which("osascript") is None, reason="needs osascript (macOS) to run JavaScript")

SETTINGS = {"year": 2026, "fromYear": None, "toYear": None, "smoothDays": 1}


def run_js(expression):
    """Evaluate a JavaScript expression with TrendLogic loaded; returns the JSON-decoded result."""
    script = (f'ObjC.import("Foundation");\n'
              f'function run() {{\n'
              f'  eval($.NSString.stringWithContentsOfFileEncodingError($({json.dumps(str(LOGIC))}), $.NSUTF8StringEncoding, null).js);\n'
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


def by_key(result):
    return {line["key"]: line for line in result["lines"]}


STATS = make_stats({2020: (1, 5, 9), 2021: (0, 4, 12), 2022: (2, 6, 8), 2026: (3, 7, 10)})


def test_selected_year_gives_a_daily_high_mean_and_low_line():
    r = chart(STATS)
    lines = by_key(r)
    assert [lines[k]["values"][0] for k in ("max", "mean", "min")] == [10.0, 7.0, 3.0]
    assert lines["max"]["label"] == "2026 daily high" and lines["min"]["label"] == "2026 daily low"
    assert lines["mean"]["label"] == "2026 daily mean"


def test_gray_band_is_the_lowest_daily_low_and_highest_daily_high_over_all_years_by_default():
    r = chart(STATS)
    assert r["range"]["low"][100] == 0.0 and r["range"]["high"][100] == 12.0  # 2021 has the lowest low and the highest high
    assert r["range"]["label"] == "All years 2020-2026: lowest daily low to highest daily high"


def test_band_follows_the_chosen_range_of_years_and_the_selected_year_can_be_outside_it():
    r = chart(STATS, fromYear=2022, toYear=2022)
    assert r["range"]["low"][0] == 2.0 and r["range"]["high"][0] == 8.0
    assert r["range"]["label"] == "All years 2022-2022: lowest daily low to highest daily high"
    assert by_key(r)["mean"]["values"][0] == 7.0  # 2026 is still drawn


def test_range_with_no_years_has_no_band_and_a_note():
    r = chart(STATS, fromYear=2030, toYear=2031)
    assert r["range"] is None and r["notes"] and by_key(r)


def test_selected_year_without_data_is_noted_and_has_no_lines():
    r = chart(STATS, year=1999)
    assert r["lines"] == [] and "No data for 1999." in r["notes"]
    assert r["range"] is not None


def test_partial_year_says_how_far_it_goes_and_is_noted_when_gappy():
    partial = {name: {"2026": [1.0] * 10 + [None] * 100 + [2.0] * 100 + [None] * 155} for name in ("mean", "min", "max")}
    r = chart(partial)
    assert by_key(r)["mean"]["label"] == "2026 daily mean (through Jul 29)"
    assert any(n.startswith("2026: data for 110 of the 210 days") for n in r["notes"])


def test_smoothing_applies_to_the_year_lines_but_not_to_the_band():
    spiky = {"mean": {"2026": [0.0, 10.0] * 182 + [0.0], "2025": flat(5.0)},
             "min": {"2026": flat(0.0), "2025": [0.0, 10.0] * 182 + [0.0]},
             "max": {"2026": [0.0, 10.0] * 182 + [0.0], "2025": [0.0, 10.0] * 182 + [0.0]}}
    raw = chart(spiky)
    smooth = chart(spiky, smoothDays=3)
    assert by_key(raw)["mean"]["values"][1] == 10.0 and by_key(smooth)["mean"]["values"][1] == pytest.approx(10 / 3)
    assert smooth["range"]["high"] == raw["range"]["high"]


def test_smoothing_matches_a_pandas_centered_rolling_mean_with_gaps():
    values = [1.0, 2.0, None, 8.0, 3.0, None, None, 6.0, 7.0, 2.0]
    for days in (3, 5, 7):
        got = run_js(f"TrendLogic.smooth({json.dumps(values)}, {days})")
        want = pd.Series(values, dtype="float").rolling(days, center=True, min_periods=1).mean()
        assert [None if v is None else pytest.approx(v) for v in got] == [None if pd.isna(v) else pytest.approx(v) for v in want]


def test_date_labels():
    assert run_js("[TrendLogic.dateLabel(0), TrendLogic.dateLabel(31), TrendLogic.dateLabel(59), TrendLogic.dateLabel(364)]") == [
        "Jan 1", "Feb 1", "Mar 1", "Dec 31"]


# ---- compare year, hourly values and the time span

def test_compare_year_adds_a_second_set_of_three_lines_marked_as_series_b():
    r = chart(STATS, compareYear=2020)
    lines = r["lines"]
    assert [(l["series"], l["key"]) for l in lines] == [("a", "max"), ("a", "mean"), ("a", "min"), ("b", "max"), ("b", "mean"), ("b", "min")]
    assert lines[4]["label"] == "2020 daily mean" and lines[4]["values"][0] == 5.0


def test_compare_year_without_data_is_noted():
    r = chart(STATS, compareYear=1999)
    assert len(r["lines"]) == 3 and "No data for 1999." in r["notes"]


def hourly_chart(stats, a, b, **override):
    s = {**SETTINGS, **override}
    return run_js(f"TrendLogic.hourlyChart({json.dumps(stats)}, {json.dumps(a)}, {json.dumps(b)}, {json.dumps(s)})")


def test_hourly_chart_has_one_line_per_year_over_the_daily_band_repeated_for_each_hour():
    a = [float(i) for i in range(8760)]
    r = hourly_chart(STATS, a, None)
    assert [(l["series"], l["key"], l["label"]) for l in r["lines"]] == [("a", "hourly", "2026 hourly")]
    assert len(r["range"]["low"]) == 8760 and r["range"]["low"][0] == 0.0 and r["range"]["high"][8759] == 12.0
    r2 = hourly_chart(STATS, a, a, compareYear=2025)
    assert [l["series"] for l in r2["lines"]] == ["a", "b"] and r2["lines"][1]["label"] == "2025 hourly"


def test_hourly_chart_notes_a_year_with_no_hourly_file():
    r = hourly_chart(STATS, None, None, compareYear=2025)
    assert r["lines"] == [] and r["notes"] == ["No hourly data for 2026.", "No hourly data for 2025."]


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


def test_hourly_band_is_repeated_over_local_days_not_utc_days():
    stats = make_stats({2026: (3, 7, 10)})
    stats["min"]["2026"][0] = 1.0   # local Jan 1 has a different low than the other days
    day = [-1] * 5 + [0] * 24 + [1] * 24 + [-1] * (8760 - 53)  # a stand-in for localHours(...).day
    r = run_js(f"TrendLogic.hourlyChart({json.dumps(stats)}, null, null, {json.dumps(SETTINGS)}, {json.dumps(day)})")
    assert r["range"]["low"][4] is None and r["range"]["low"][5] == 1.0 and r["range"]["low"][28] == 1.0
    assert r["range"]["low"][29] == 3.0
