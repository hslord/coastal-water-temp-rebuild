from datetime import UTC, date, datetime

import pytest
from helpers import SETTINGS

from coastal_water_temp import daily, hourly, means
from coastal_water_temp.adapters.errors import BlockedError
from coastal_water_temp.daily import DailyRow
from coastal_water_temp.jobs import monthly
from coastal_water_temp.means import MeanRow
from coastal_water_temp.recent_readings import write_recent

REGION = """id = "t"
title = "T"
timezone = "America/New_York"
[[stations]]
id = "44007"
source = "ndbc"
name = "Buoy"
lat = 41.0
lon = -70.0
[[stations]]
id = "44005"
source = "ndbc"
name = "Retired buoy"
lat = 41.0
lon = -70.0
[[stations]]
id = "8447930"
source = "coops"
name = "Woods Hole"
lat = 41.0
lon = -70.0
"""
NOW = datetime(2027, 1, 20, 12, 0, tzinfo=UTC)


def utc(*a):
    return datetime(*a, tzinfo=UTC)


class Fake:
    """hourly data per (station, year); records every request."""

    def __init__(self, data):
        self.data, self.calls = data, []

    def __call__(self, station, year, feature="water_temp"):
        if feature != "water_temp":  # the other features are tested separately; .calls tracks water temperature
            return self.data.get((station, year, feature), [])
        self.calls.append((station, year))
        return self.data.get((station, year), [])


def setup(tmp_path, recent_stations=("44007", "8447930"), rows=(), with_daily=True, with_hourly=True):
    region = tmp_path / "t.toml"
    region.write_text(REGION)
    data = tmp_path / "data"
    write_recent(data / "recent" / "t.csv", {s: (utc(2027, 1, 20, 10), 50.0) for s in recent_stations})
    if rows:
        means.write_means(data / "means" / "t.csv", list(rows))
        if with_daily:  # the daily files are as far along as the means
            daily.write_daily(daily.daily_path(data, "t", "water_temp"),
                              [DailyRow(r.station_id, date(r.year, r.month, 1), r.n_obs, r.mean_f, r.mean_f, r.mean_f) for r in rows])
        if with_hourly:  # and so are the hourly files
            for st in ("44007", "44005", "8447930"):
                for feature in daily.FEATURES:
                    for year in range(min(r.year for r in rows), 2027):
                        hourly.write_hourly(hourly.hourly_path(data, "t", st, feature, year), year, [None] * hourly.HOURS)
    return region, data


def run(tmp_path, fake_ndbc, fake_coops, **kw):
    region, data = setup(tmp_path, **kw)
    fetch = {"ndbc": fake_ndbc, "coops": fake_coops}
    return monthly.run(region, data, tmp_path / "cache", tmp_path / "site", NOW, SETTINGS, fetch), data


def h(y, m=1):
    return [(utc(y, m, 1, 12), 40.0), (utc(y, m, 1, 13), 42.0)]


def test_first_run_backfills_and_uses_last_completed_year(tmp_path):
    ndbc = Fake({("44007", 2025): h(2025), ("44007", 2026): h(2026), ("44005", 2024): h(2024)})
    cps = Fake({("8447930", 2026): h(2026)})
    (end, n), data = run(tmp_path, ndbc, cps)
    assert end == 2026 and n == 4
    rows = means.read_means(data / "means" / "t.csv")
    assert {(r.station_id, r.year) for r in rows} == {("44007", 2025), ("44007", 2026), ("44005", 2024), ("8447930", 2026)}
    assert (tmp_path / "site" / "t.html").exists()


def test_year_waits_until_both_sources_have_it(tmp_path):
    ndbc = Fake({("44007", 2025): h(2025)})  # NDBC has no 2026 file yet
    cps = Fake({("8447930", 2025): h(2025), ("8447930", 2026): h(2026)})
    (end, _), data = run(tmp_path, ndbc, cps)
    assert end == 2025
    assert all(r.year <= 2025 for r in means.read_means(data / "means" / "t.csv"))


def test_retired_station_does_not_block_a_year(tmp_path):
    ndbc = Fake({("44007", 2026): h(2026)})
    cps = Fake({("8447930", 2026): h(2026)})
    (end, _), _ = run(tmp_path, ndbc, cps, recent_stations=("44007", "8447930"))  # 44005 has no recent reading
    assert end == 2026


def test_second_run_fetches_only_years_after_the_last_stored_year(tmp_path):
    rows = [MeanRow("44007", 2025, 1, 2, 41.0), MeanRow("8447930", 2025, 1, 2, 41.0), MeanRow("44005", 2024, 1, 2, 41.0)]
    ndbc = Fake({("44007", 2026): h(2026), ("44007", 2025): h(2025)})
    cps = Fake({("8447930", 2026): h(2026), ("8447930", 2025): h(2025)})
    (end, n), data = run(tmp_path, ndbc, cps, rows=rows)
    assert end == 2026 and n == 2
    # 2026 is probed to find the end year; no request reaches back to 2025 or earlier except 44005's 2025
    assert ("44007", 2025) not in ndbc.calls and ("8447930", 2025) not in cps.calls
    assert ("44005", 2025) in ndbc.calls and ("44005", 2024) not in ndbc.calls
    assert len(means.read_means(data / "means" / "t.csv")) == 5


def test_rerun_with_unchanged_input_gives_identical_means(tmp_path):
    ndbc = Fake({("44007", 2026): h(2026)})
    cps = Fake({("8447930", 2026): h(2026)})
    _, data = run(tmp_path, ndbc, cps)
    first = (data / "means" / "t.csv").read_bytes()
    region = tmp_path / "t.toml"
    monthly.run(region, data, tmp_path / "cache", tmp_path / "site", NOW, SETTINGS, {"ndbc": ndbc, "coops": cps})
    assert (data / "means" / "t.csv").read_bytes() == first


def test_block_leaves_stored_means_unchanged(tmp_path):
    rows = [MeanRow("44007", 2025, 1, 2, 41.0)]
    region, data = setup(tmp_path, rows=rows)
    before = (data / "means" / "t.csv").read_bytes()

    def blocked(station, year, feature="water_temp"):
        raise BlockedError("HTTP 403")

    with pytest.raises(BlockedError):
        monthly.run(region, data, tmp_path / "cache", tmp_path / "site", NOW, SETTINGS, {"ndbc": Fake({("44007", 2026): h(2026)}), "coops": blocked})
    assert (data / "means" / "t.csv").read_bytes() == before


def test_no_active_station_for_a_source_is_an_error(tmp_path):
    with pytest.raises(RuntimeError, match="recent job"):
        run(tmp_path, Fake({}), Fake({}), recent_stations=("44007",))


def test_reading_stamped_in_the_previous_year_merges_into_one_december_row(tmp_path):
    rows = [MeanRow("44007", 2025, 12, 700, 40.0), MeanRow("8447930", 2025, 12, 700, 40.0), MeanRow("44005", 2024, 12, 700, 40.0)]
    spill = [(utc(2025, 12, 31, 23), 50.0)] + h(2026)  # the 2026 file carries one reading stamped 2025-12-31 23:xx
    ndbc = Fake({("44007", 2026): spill})
    cps = Fake({("8447930", 2026): h(2026)})
    _, data = run(tmp_path, ndbc, cps, rows=rows)
    stored = [r for r in means.read_means(data / "means" / "t.csv") if (r.station_id, r.year, r.month) == ("44007", 2025, 12)]
    assert len(stored) == 1 and stored[0].n_obs == 701


def test_year_not_yet_published_by_one_source_leaves_the_end_year_unchanged(tmp_path):
    rows = [MeanRow(s, 2025, 1, 2, 41.0) for s in ("44007", "8447930")] + [MeanRow("44005", 2024, 1, 2, 41.0)]
    ndbc = Fake({})  # NDBC has no 2026 file yet
    cps = Fake({("8447930", 2026): h(2026)})
    (end, _), data = run(tmp_path, ndbc, cps, rows=rows)
    assert end == 2025
    assert all(r.year <= 2025 for r in means.read_means(data / "means" / "t.csv"))
    # only the years after the stored end year were probed
    assert {y for _, y in ndbc.calls if y != 2025} == {2026}


def test_first_run_with_no_year_that_both_sources_have_is_an_error(tmp_path):
    with pytest.raises(RuntimeError, match="no completed year"):
        run(tmp_path, Fake({("44007", 2026): h(2026)}), Fake({("8447930", 2025): h(2025)}))


def test_all_features_write_monthly_and_daily_files(tmp_path):
    ndbc = Fake({("44007", 2026): h(2026), ("44007", 2026, "wind"): [(utc(2026, 1, 1, 12), 10.0)]})
    cps = Fake({("8447930", 2026): h(2026), ("8447930", 2026, "water_level"): [(utc(2026, 1, 1, 12), 3.5)]})
    _, data = run(tmp_path, ndbc, cps)
    wind = daily.read_daily(daily.daily_path(data, "t", "wind"))
    assert [(r.station_id, r.date, r.mean) for r in wind] == [("44007", date(2026, 1, 1), 10.0)]
    assert [r.station_id for r in means.read_means(means.means_path(data, "t", "wind"))] == ["44007"]
    level = daily.read_daily(daily.daily_path(data, "t", "water_level"))
    assert [(r.station_id, r.mean) for r in level] == [("8447930", 3.5)]
    water = daily.read_daily(daily.daily_path(data, "t", "water_temp"))
    assert {r.station_id for r in water} == {"44007", "8447930"} and water[0].n_obs == 2
    # the water temperature means file keeps its original name
    assert (data / "means" / "t.csv").exists() and (data / "means" / "t_wind.csv").exists()


def test_ndbc_is_never_asked_for_water_level(tmp_path):
    asked = []

    def ndbc(station, year, feature="water_temp"):
        asked.append(feature)
        return h(2026) if feature == "water_temp" else []

    run(tmp_path, ndbc, Fake({("8447930", 2026): h(2026)}))
    assert "water_level" not in asked and {"air_temp", "wind"} <= set(asked)


def test_a_station_that_does_not_measure_a_feature_has_no_rows_for_it(tmp_path):
    ndbc = Fake({("44007", 2026): h(2026)})
    cps = Fake({("8447930", 2026): h(2026)})
    _, data = run(tmp_path, ndbc, cps)
    assert daily.read_daily(daily.daily_path(data, "t", "wind")) == []


def test_current_year_daily_rows_from_the_recent_job_are_kept(tmp_path):
    region, data = setup(tmp_path)
    keep = DailyRow("44007", date(2027, 1, 5), 24, 33.0, 33.0, 33.0)
    daily.write_daily(daily.daily_path(data, "t", "water_temp"), [keep])
    ndbc = Fake({("44007", 2026): h(2026)})
    cps = Fake({("8447930", 2026): h(2026)})
    monthly.run(region, data, tmp_path / "cache", tmp_path / "site", NOW, SETTINGS, {"ndbc": ndbc, "coops": cps})
    assert keep in daily.read_daily(daily.daily_path(data, "t", "water_temp"))


def test_a_fetched_station_year_replaces_daily_rows_stored_for_it(tmp_path):
    region, data = setup(tmp_path)
    daily.write_daily(daily.daily_path(data, "t", "water_temp"), [DailyRow("44007", date(2026, 1, 1), 7, 99.0, 99.0, 99.0)])
    ndbc = Fake({("44007", 2026): h(2026)})
    cps = Fake({("8447930", 2026): h(2026)})
    monthly.run(region, data, tmp_path / "cache", tmp_path / "site", NOW, SETTINGS, {"ndbc": ndbc, "coops": cps})
    row = next(r for r in daily.read_daily(daily.daily_path(data, "t", "water_temp"))
               if (r.station_id, r.date) == ("44007", date(2026, 1, 1)))
    assert (row.n_obs, row.mean) == (2, 41.0)


def test_block_leaves_daily_files_unchanged(tmp_path):
    region, data = setup(tmp_path)
    p = daily.daily_path(data, "t", "wind")
    daily.write_daily(p, [DailyRow("44007", date(2025, 6, 1), 24, 5.0, 5.0, 5.0)])
    before = p.read_bytes()

    def blocked(station, year, feature="water_temp"):
        if feature == "wind":
            raise BlockedError("HTTP 403")
        return h(2026)

    with pytest.raises(BlockedError):
        monthly.run(region, data, tmp_path / "cache", tmp_path / "site", NOW, SETTINGS, {"ndbc": blocked, "coops": Fake({("8447930", 2026): h(2026)})})
    assert p.read_bytes() == before
    assert not daily.daily_path(data, "t", "water_temp").exists()


def test_daily_is_backfilled_from_existing_means_without_touching_the_means(tmp_path):
    # monthly means already run through 2026, but there is no daily file yet
    rows = [MeanRow("44007", 2026, 1, 2, 41.0), MeanRow("8447930", 2026, 1, 2, 41.0), MeanRow("44005", 2024, 1, 2, 41.0)]
    ndbc = Fake({("44007", 2026): h(2026)})
    cps = Fake({("8447930", 2026): h(2026)})
    (end, n), data = run(tmp_path, ndbc, cps, rows=rows, with_daily=False)
    assert end == 2026 and n == 0  # no new monthly rows
    assert {(r.station_id, r.year, r.n_obs) for r in means.read_means(data / "means" / "t.csv")} == {
        ("44007", 2026, 2), ("8447930", 2026, 2), ("44005", 2024, 2)}  # n_obs not doubled
    water = daily.read_daily(daily.daily_path(data, "t", "water_temp"))
    assert {r.station_id for r in water} == {"44007", "8447930"}


def test_a_complete_daily_file_is_not_refetched(tmp_path):
    rows = [MeanRow("44007", 2025, 1, 2, 41.0), MeanRow("8447930", 2025, 1, 2, 41.0), MeanRow("44005", 2024, 1, 2, 41.0)]
    region, data = setup(tmp_path, rows=rows)
    daily.write_daily(daily.daily_path(data, "t", "water_temp"),
                      [DailyRow(s, date(2025, 1, 1), 2, 41.0, 41.0, 41.0) for s in ("44007", "8447930")] + [DailyRow("44005", date(2024, 1, 1), 2, 41.0, 41.0, 41.0)])
    ndbc = Fake({("44007", 2026): h(2026)})
    cps = Fake({("8447930", 2026): h(2026)})
    monthly.run(region, data, tmp_path / "cache", tmp_path / "site", NOW, SETTINGS, {"ndbc": ndbc, "coops": cps})
    assert ("44007", 2025) not in ndbc.calls and ("8447930", 2025) not in cps.calls


def test_completed_years_with_means_but_no_hourly_file_are_fetched_and_earlier_years_are_not_asked_for(tmp_path):
    rows = [MeanRow("44007", 2024, 1, 2, 41.0), MeanRow("44007", 2025, 1, 2, 41.0)]  # the station's first year with data is 2024
    ndbc = Fake({("44007", 2024): [(utc(2024, 3, 1, 15), 40.0)], ("44007", 2025): [(utc(2025, 3, 1, 5), 41.0)], ("44007", 2026): h(2026)})
    cps = Fake({("8447930", 2026): h(2026)})
    _, data = run(tmp_path, ndbc, cps, rows=rows, with_hourly=False)
    assert hourly.read_hourly(hourly.hourly_path(data, "t", "44007", "water_temp", 2024))[59 * 24 + 15] == 40.0
    assert hourly.read_hourly(hourly.hourly_path(data, "t", "44007", "water_temp", 2025))[59 * 24 + 5] == 41.0
    assert hourly.read_hourly(hourly.hourly_path(data, "t", "44007", "water_temp", 2026)) is not None
    assert ("44007", 2023) not in ndbc.calls and ("44007", 2020) not in ndbc.calls  # before the station's first year


def test_a_station_that_does_not_measure_a_feature_gets_no_hourly_file(tmp_path):
    ndbc = Fake({("44007", 2026): h(2026)})
    cps = Fake({("8447930", 2026): h(2026)})
    _, data = run(tmp_path, ndbc, cps)
    assert not hourly.hourly_path(data, "t", "44007", "wind", 2026).exists()


def test_a_year_with_hourly_means_and_daily_files_is_not_refetched(tmp_path):
    rows = [MeanRow("44007", 2025, 1, 2, 41.0), MeanRow("8447930", 2025, 1, 2, 41.0), MeanRow("44005", 2025, 1, 2, 41.0)]
    ndbc = Fake({("44007", 2026): h(2026)})
    cps = Fake({("8447930", 2026): h(2026)})
    run(tmp_path, ndbc, cps, rows=rows)
    assert ("44007", 2025) not in ndbc.calls and ("8447930", 2025) not in cps.calls


def test_daily_rows_are_local_days_and_the_evening_of_dec_31_joins_across_years(tmp_path):
    # Eastern time is UTC-5 in winter: 2026-01-01 02:00 UTC is 2025-12-31 21:00 local, and 12:00 UTC is 07:00 local on Jan 1
    ndbc = Fake({("44007", 2026): [(utc(2026, 1, 1, 2), 30.0), (utc(2026, 1, 1, 12), 40.0)],
                 ("44007", 2025): [(utc(2025, 12, 31, 20), 20.0)]})  # 15:00 local on Dec 31
    cps = Fake({("8447930", 2026): h(2026)})
    region, data = setup(tmp_path)
    monthly.run(region, data, tmp_path / "cache", tmp_path / "site", NOW, SETTINGS, {"ndbc": ndbc, "coops": cps})
    rows = {r.date: r for r in daily.read_daily(daily.daily_path(data, "t", "water_temp")) if r.station_id == "44007"}
    dec31, jan1 = rows[date(2025, 12, 31)], rows[date(2026, 1, 1)]
    assert (dec31.n_obs, dec31.mean, dec31.min, dec31.max) == (2, 25.0, 20.0, 30.0)  # 15:00 from the 2025 data plus 21:00 from the 2026 data
    assert (jan1.n_obs, jan1.mean) == (1, 40.0)
