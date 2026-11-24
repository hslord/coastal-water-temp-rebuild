from datetime import UTC, date, datetime

from coastal_water_temp import daily
from coastal_water_temp.daily import DailyRow


def utc(*a):
    return datetime(*a, tzinfo=UTC)


def test_daily_rows_group_by_utc_day_and_average():
    hourly = [(utc(2024, 1, 1, 0), 10.0), (utc(2024, 1, 1, 1), 20.0), (utc(2024, 1, 1, 23), 60.0),
              (utc(2024, 1, 2, 0), 5.0)]
    assert daily.daily_rows("A", hourly) == [DailyRow("A", date(2024, 1, 1), 3, 30.0, 10.0, 60.0), DailyRow("A", date(2024, 1, 2), 1, 5.0, 5.0, 5.0)]


def test_a_day_with_no_values_has_no_row():
    assert daily.daily_rows("A", [(utc(2024, 1, 3, 5), 1.0)])[0].date == date(2024, 1, 3)
    assert daily.daily_rows("A", []) == []


def test_write_read_round_trip_is_sorted_and_identical_on_rerun(tmp_path):
    rows = [DailyRow("B", date(2024, 1, 2), 2, 1.5, 1.0, 2.0), DailyRow("A", date(2024, 1, 2), 1, 2.0, 2.0, 2.0), DailyRow("A", date(2024, 1, 1), 24, 3.12345, 0.5, 9.87654)]
    p = tmp_path / "daily" / "r_wind.csv"
    daily.write_daily(p, rows)
    first = p.read_text()
    assert first.splitlines() == ["station_id,date,n_obs,mean,min,max", "A,2024-01-01,24,3.123,0.500,9.877", "A,2024-01-02,1,2.000,2.000,2.000", "B,2024-01-02,2,1.500,1.000,2.000"]
    daily.write_daily(p, daily.read_daily(p))
    assert p.read_text() == first


def test_read_missing_file_is_empty(tmp_path):
    assert daily.read_daily(tmp_path / "none.csv") == []


def test_merge_duplicates_weights_by_n_obs():
    rows = [DailyRow("A", date(2008, 12, 31), 1, 10.0, 10.0, 10.0), DailyRow("A", date(2008, 12, 31), 3, 20.0, 15.0, 25.0), DailyRow("A", date(2009, 1, 1), 2, 7.0, 7.0, 7.0)]
    merged = {r.date: r for r in daily.merge_duplicates(rows)}
    assert merged[date(2008, 12, 31)] == DailyRow("A", date(2008, 12, 31), 4, 17.5, 10.0, 25.0)
    assert merged[date(2009, 1, 1)].n_obs == 2


def test_daily_path_has_region_and_feature():
    assert daily.daily_path("data", "northern-atlantic-coast", "wind").as_posix() == "data/daily/northern-atlantic-coast_wind.csv"


def test_replace_from_replaces_only_that_stations_days_from_begin():
    rows = [DailyRow("A", date(2026, 1, 1), 1, 1.0, 1.0, 1.0), DailyRow("A", date(2026, 1, 5), 1, 2.0, 2.0, 2.0), DailyRow("B", date(2026, 1, 5), 1, 3.0, 3.0, 3.0)]
    out = daily.replace_from(rows, "A", date(2026, 1, 5), [DailyRow("A", date(2026, 1, 6), 4, 9.0, 9.0, 9.0)])
    assert sorted((r.station_id, r.date) for r in out) == [("A", date(2026, 1, 1)), ("A", date(2026, 1, 6)), ("B", date(2026, 1, 5))]


def test_keep_fuller_keeps_the_row_with_more_observations():
    rows = [DailyRow("A", date(2026, 1, 1), 24, 1.0, 1.0, 1.0)]
    out = daily.keep_fuller(rows, [DailyRow("A", date(2026, 1, 1), 3, 9.0, 9.0, 9.0), DailyRow("A", date(2026, 1, 2), 3, 5.0, 5.0, 5.0)])
    assert {r.date: r.n_obs for r in out} == {date(2026, 1, 1): 24, date(2026, 1, 2): 3}
    out = daily.keep_fuller(rows, [DailyRow("A", date(2026, 1, 1), 24, 7.0, 7.0, 7.0)])
    assert out[0].mean == 1.0  # a tie keeps the stored row


def test_a_file_without_the_min_and_max_columns_is_treated_as_not_stored(tmp_path):
    p = tmp_path / "old.csv"
    p.write_text("station_id,date,n_obs,mean\nA,2024-01-01,24,3.000\n")
    assert daily.read_daily(p) == []


def test_screen_uses_the_means_rule_per_calendar_day_and_statistic():
    rows = [DailyRow("A", date(2000 + k, 6, 1), 24, 70.0, 68.0, 72.0) for k in range(8)]
    rows.append(DailyRow("A", date(2010, 6, 1), 24, 70.0, 68.0, 87.0))  # the high is exactly 15 above the median: left out
    rows.append(DailyRow("A", date(2011, 6, 1), 24, 70.0, 68.0, 86.9))  # 14.9 above: kept
    out = daily.screen(rows, 15.0, 8)
    assert out == {("A", date(2010, 6, 1), "max")}


def test_screen_needs_enough_years_of_that_day():
    rows = [DailyRow("A", date(2000 + k, 6, 1), 24, 70.0, 68.0, 72.0) for k in range(6)]
    rows.append(DailyRow("A", date(2010, 6, 1), 24, 70.0, 0.0, 100.0))
    assert daily.screen(rows, 15.0, 8) == set()  # only 7 years of that day
    assert daily.screen(rows, 15.0, 7) != set()


def test_daily_rows_can_group_by_local_calendar_days():
    from zoneinfo import ZoneInfo
    ny = ZoneInfo("America/New_York")
    hourly = [(utc(2024, 1, 2, 3), 1.0),    # 22:00 on Jan 1 local (EST, UTC-5)
              (utc(2024, 1, 2, 4), 3.0),    # 23:00 on Jan 1
              (utc(2024, 1, 2, 5), 8.0),    # 00:00 on Jan 2
              (utc(2024, 7, 2, 3), 6.0)]    # 23:00 on Jul 1 local (EDT, UTC-4)
    local = {r.date: (r.n_obs, r.mean) for r in daily.daily_rows("A", hourly, ny)}
    assert local == {date(2024, 1, 1): (2, 2.0), date(2024, 1, 2): (1, 8.0), date(2024, 7, 1): (1, 6.0)}
    utc_days = {r.date: r.n_obs for r in daily.daily_rows("A", hourly)}
    assert utc_days == {date(2024, 1, 2): 3, date(2024, 7, 2): 1}


def test_a_local_day_with_a_clock_change_has_23_or_25_hours():
    from datetime import timedelta
    from zoneinfo import ZoneInfo
    ny = ZoneInfo("America/New_York")
    def day(y, m, d):  # every UTC hour from local midnight to the next local midnight
        start = datetime(y, m, d, tzinfo=ny).astimezone(UTC)
        end = datetime(y, m, d, tzinfo=ny) + timedelta(days=1)
        end = end.replace(tzinfo=ny).astimezone(UTC)
        return [(start + timedelta(hours=k), 1.0) for k in range(int((end - start).total_seconds() // 3600))]
    assert daily.daily_rows("A", day(2024, 3, 10), ny)[0].n_obs == 23   # clocks go forward
    assert daily.daily_rows("A", day(2024, 11, 3), ny)[0].n_obs == 25   # clocks go back
