from datetime import UTC, date, datetime

from coastal_water_temp import daily
from coastal_water_temp.daily import DailyRow


def utc(*a):
    return datetime(*a, tzinfo=UTC)


def test_daily_rows_group_by_utc_day_and_average():
    hourly = [(utc(2024, 1, 1, 0), 10.0), (utc(2024, 1, 1, 1), 20.0), (utc(2024, 1, 1, 23), 60.0),
              (utc(2024, 1, 2, 0), 5.0)]
    assert daily.daily_rows("A", hourly) == [DailyRow("A", date(2024, 1, 1), 3, 30.0), DailyRow("A", date(2024, 1, 2), 1, 5.0)]


def test_a_day_with_no_values_has_no_row():
    assert daily.daily_rows("A", [(utc(2024, 1, 3, 5), 1.0)])[0].date == date(2024, 1, 3)
    assert daily.daily_rows("A", []) == []


def test_write_read_round_trip_is_sorted_and_identical_on_rerun(tmp_path):
    rows = [DailyRow("B", date(2024, 1, 2), 2, 1.5), DailyRow("A", date(2024, 1, 2), 1, 2.0), DailyRow("A", date(2024, 1, 1), 24, 3.12345)]
    p = tmp_path / "daily" / "r_wind.csv"
    daily.write_daily(p, rows)
    first = p.read_text()
    assert first.splitlines() == ["station_id,date,n_obs,mean", "A,2024-01-01,24,3.123", "A,2024-01-02,1,2.000", "B,2024-01-02,2,1.500"]
    daily.write_daily(p, daily.read_daily(p))
    assert p.read_text() == first


def test_read_missing_file_is_empty(tmp_path):
    assert daily.read_daily(tmp_path / "none.csv") == []


def test_merge_duplicates_weights_by_n_obs():
    rows = [DailyRow("A", date(2008, 12, 31), 1, 10.0), DailyRow("A", date(2008, 12, 31), 3, 20.0), DailyRow("A", date(2009, 1, 1), 2, 7.0)]
    merged = {r.date: r for r in daily.merge_duplicates(rows)}
    assert merged[date(2008, 12, 31)] == DailyRow("A", date(2008, 12, 31), 4, 17.5)
    assert merged[date(2009, 1, 1)].n_obs == 2


def test_daily_path_has_region_and_feature():
    assert daily.daily_path("data", "northern-atlantic-coast", "wind").as_posix() == "data/daily/northern-atlantic-coast_wind.csv"


def test_replace_from_replaces_only_that_stations_days_from_begin():
    rows = [DailyRow("A", date(2026, 1, 1), 1, 1.0), DailyRow("A", date(2026, 1, 5), 1, 2.0), DailyRow("B", date(2026, 1, 5), 1, 3.0)]
    out = daily.replace_from(rows, "A", date(2026, 1, 5), [DailyRow("A", date(2026, 1, 6), 4, 9.0)])
    assert sorted((r.station_id, r.date) for r in out) == [("A", date(2026, 1, 1)), ("A", date(2026, 1, 6)), ("B", date(2026, 1, 5))]


def test_keep_fuller_keeps_the_row_with_more_observations():
    rows = [DailyRow("A", date(2026, 1, 1), 24, 1.0)]
    out = daily.keep_fuller(rows, [DailyRow("A", date(2026, 1, 1), 3, 9.0), DailyRow("A", date(2026, 1, 2), 3, 5.0)])
    assert {r.date: r.n_obs for r in out} == {date(2026, 1, 1): 24, date(2026, 1, 2): 3}
    out = daily.keep_fuller(rows, [DailyRow("A", date(2026, 1, 1), 24, 7.0)])
    assert out[0].mean == 1.0  # a tie keeps the stored row
