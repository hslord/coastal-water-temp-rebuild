from datetime import UTC, datetime

from coastal_water_temp import hourly


def utc(*a):
    return datetime(*a, tzinfo=UTC)


def test_hour_index_matches_in_leap_and_normal_years_and_skips_feb_29():
    assert hourly.hour_index(utc(2024, 1, 1, 0)) == 0
    assert hourly.hour_index(utc(2024, 3, 1, 5)) == hourly.hour_index(utc(2025, 3, 1, 5)) == 59 * 24 + 5
    assert hourly.hour_index(utc(2024, 12, 31, 23)) == hourly.HOURS - 1
    assert hourly.hour_index(utc(2024, 2, 29, 12)) is None


def test_set_values_fills_only_that_years_hours_and_keeps_the_rest():
    first = hourly.set_values(None, 2025, [(utc(2025, 1, 1, 0), 1.234), (utc(2024, 12, 31, 23), 9.0), (utc(2025, 1, 1, 1), 2.0)])
    assert first[0] == 1.23 and first[1] == 2.0 and sum(v is not None for v in first) == 2  # the 2024 hour is ignored
    second = hourly.set_values(first, 2025, [(utc(2025, 1, 1, 1), 5.0), (utc(2025, 1, 1, 2), 6.0)])
    assert second[:3] == [1.23, 5.0, 6.0]  # the new value replaced the old one; hour 0 was kept


def test_write_and_read_round_trip(tmp_path):
    p = hourly.hourly_path(tmp_path, "r", "8447930", "wind", 2025)
    assert hourly.read_hourly(p) is None
    values = hourly.set_values(None, 2025, [(utc(2025, 6, 1, 3), 7.5)])
    hourly.write_hourly(p, 2025, values)
    assert p.name == "8447930_wind_2025.json" and hourly.read_hourly(p) == values


def test_prune_deletes_only_years_before_the_window(tmp_path):
    for year in (2022, 2023, 2024, 2026):
        hourly.write_hourly(hourly.hourly_path(tmp_path, "r", "A", "wind", year), year, [None] * hourly.HOURS)
    assert hourly.first_year(utc(2026, 11, 24), 3) == 2024
    assert hourly.prune(tmp_path, "r", utc(2026, 11, 24), 3) == 2
    assert sorted(p.name for p in (tmp_path / "hourly" / "r").iterdir()) == ["A_wind_2024.json", "A_wind_2026.json"]
