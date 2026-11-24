from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from helpers import SETTINGS

from coastal_water_temp import daily, hourly, means
from coastal_water_temp.adapters import coops
from coastal_water_temp.adapters.errors import BlockedError
from coastal_water_temp.daily import DailyRow
from coastal_water_temp.jobs import recent
from coastal_water_temp.means import MeanRow
from coastal_water_temp.recent_readings import read_recent, write_recent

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
id = "8447930"
source = "coops"
name = "Woods Hole"
lat = 41.0
lon = -70.0
[[stations]]
id = "8454000"
source = "coops"
name = "Providence"
lat = 41.0
lon = -70.0
"""
NOW = datetime(2026, 11, 9, 21, 0, tzinfo=UTC)
NOOP = {"ndbc": lambda station, feature, begin, now: [], "coops": lambda station, feature, begin, now: []}


def utc(*a):
    return datetime(*a, tzinfo=UTC)


def setup(tmp_path, stored=None):
    region = tmp_path / "t.toml"
    region.write_text(REGION)
    data = tmp_path / "data"
    means.write_means(data / "means" / "t.csv", [MeanRow("44007", 2025, 1, 2, 15.0)])
    if stored:
        write_recent(data / "recent" / "t.csv", stored)
    return region, data


def adapters(ndbc_latest, coops_latest):
    return {"ndbc": ndbc_latest, "coops": coops_latest}


def run(tmp_path, ad, stored=None):
    region, data = setup(tmp_path, stored)
    w = recent.run(region, data, tmp_path / "site", NOW, SETTINGS, ad, NOOP)
    return w, read_recent(data / "recent" / "t.csv"), (tmp_path / "site" / "t.html").read_text()


def test_fresh_readings_are_stored_and_shown(tmp_path):
    ad = adapters(lambda i: (utc(2026, 11, 9, 20, 30), 52.7), lambda i: (utc(2026, 11, 9, 20, 18), 57.2))
    w, recent, page = run(tmp_path, ad)
    assert w == [] and set(recent) == {"44007", "8447930", "8454000"}
    assert "57.2" in page and "52.7" in page


def test_failed_fetch_keeps_stored_reading_within_48_hours(tmp_path):
    def boom(i):
        if i == "8447930":
            raise RuntimeError("down")

    stored = {"8447930": (utc(2026, 11, 9, 9, 0), 55.0)}
    w, recent, page = run(tmp_path, adapters(lambda i: None, boom), stored)
    assert recent["8447930"] == (utc(2026, 11, 9, 9, 0), 55.0)
    assert "55.0" in page and any("8447930" in x for x in w)


def test_stored_reading_older_than_48_hours_is_blank_on_the_page(tmp_path):
    stored = {"8447930": (utc(2026, 11, 7, 20, 0), 55.0)}
    _, recent, page = run(tmp_path, adapters(lambda i: None, lambda i: None), stored)
    assert "8447930" in recent and "55.0" not in page


def test_block_stops_that_source_and_fails_the_run(tmp_path):
    calls = []

    def blocked(i):
        calls.append(i)
        raise BlockedError("HTTP 403")

    region, data = setup(tmp_path)
    with pytest.raises(RuntimeError, match="every coops station fetch failed"):
        recent.run(region, data, tmp_path / "site", NOW, SETTINGS,
                   adapters(lambda i: (utc(2026, 11, 9, 20, 30), 52.7), blocked), NOOP)
    assert calls == ["8447930"] and not (data / "recent").exists()


def test_older_reading_from_source_does_not_replace_a_newer_stored_one(tmp_path):
    stored = {"44007": (utc(2026, 11, 9, 20, 0), 50.0)}
    _, recent, _ = run(tmp_path, adapters(lambda i: (utc(2026, 11, 9, 19, 0), 49.0), lambda i: None), stored)
    assert recent["44007"] == (utc(2026, 11, 9, 20, 0), 50.0)


def test_means_file_is_not_touched(tmp_path):
    region, data = setup(tmp_path)
    p = Path(data) / "means" / "t.csv"
    before = p.read_bytes()
    recent.run(region, data, tmp_path / "site", NOW, SETTINGS, adapters(lambda i: None, lambda i: None), NOOP)
    assert p.read_bytes() == before


def test_recent_csv_round_trip(tmp_path):
    p = tmp_path / "r.csv"
    write_recent(p, {"b": (utc(2026, 1, 1, 5, 6), 1.25), "a": (utc(2026, 1, 1, 0, 0), 2.0)})
    assert p.read_text().splitlines()[1].startswith("a,2026-01-01T00:00:00Z")
    assert read_recent(p)["b"][0] == utc(2026, 1, 1, 5, 6)


def test_one_station_failing_in_a_source_only_warns(tmp_path):
    def coops(i):
        if i == "8447930":
            raise RuntimeError("down")
        return utc(2026, 11, 9, 20, 18), 57.2

    w, recent, _ = run(tmp_path, adapters(lambda i: None, coops))
    assert len(w) == 1 and set(recent) == {"8454000"}


def test_every_station_failing_raises_and_writes_nothing(tmp_path):
    def boom(i):
        raise RuntimeError("down")

    region, data = setup(tmp_path)
    with pytest.raises(RuntimeError, match="station fetch failed"):
        recent.run(region, data, tmp_path / "site", NOW, SETTINGS, adapters(boom, boom), NOOP)
    assert not (data / "recent").exists() and not (tmp_path / "site").exists()


# ---- daily means for the current year

LATEST = adapters(lambda i: None, lambda i: None)


class Fetch:
    """Fake daily fetcher: hourly data per (station, feature); records (station, feature, begin)."""

    def __init__(self, data=None):
        self.data, self.calls = data or {}, []

    def __call__(self, station, feature, begin, now):
        self.calls.append((station, feature, begin))
        got = self.data.get((station, feature), [])
        if isinstance(got, Exception):
            raise got
        return got


def day_rows(data, station, feature):
    return [r for r in daily.read_daily(daily.daily_path(data, "t", feature)) if r.station_id == station]


def run_daily(tmp_path, ndbc_fetch, coops_fetch, data_ready=False):
    region, data = setup(tmp_path)
    w = recent.run(region, data, tmp_path / "site", NOW, SETTINGS, LATEST, {"ndbc": ndbc_fetch, "coops": coops_fetch})
    return w, data


def test_first_run_fetches_from_january_1_and_stores_daily_means(tmp_path):
    cps = Fetch({("8447930", "wind"): [(utc(2026, 11, 8, 12), 10.0), (utc(2026, 11, 8, 13), 20.0)]})
    _, data = run_daily(tmp_path, Fetch(), cps)
    assert ("8447930", "wind", date(2026, 1, 1)) in cps.calls
    assert day_rows(data, "8447930", "wind") == [DailyRow("8447930", date(2026, 11, 8), 2, 15.0, 10.0, 20.0)]


def test_later_run_fetches_from_seven_days_before_the_last_stored_day_and_replaces_from_there(tmp_path):
    region, data = setup(tmp_path)
    p = daily.daily_path(data, "t", "wind")
    daily.write_daily(p, [DailyRow("8447930", date(2026, 11, 1), 24, 1.0, 1.0, 1.0), DailyRow("8447930", date(2026, 11, 6), 24, 2.0, 2.0, 2.0),
                          DailyRow("8447930", date(2026, 11, 8), 24, 3.0, 3.0, 3.0)])
    hourly.write_hourly(hourly.hourly_path(data, "t", "8447930", "wind", 2026), 2026, [None] * hourly.HOURS)  # hourly values already stored
    cps = Fetch({("8447930", "wind"): [(utc(2026, 11, 3, 12), 9.0), (utc(2026, 11, 9, 12), 8.0)]})
    recent.run(region, data, tmp_path / "site", NOW, SETTINGS, LATEST, {"ndbc": Fetch(), "coops": cps})
    assert ("8447930", "wind", date(2026, 11, 1)) in cps.calls  # 11-08 minus 7 days
    got = {r.date: r.mean for r in day_rows(data, "8447930", "wind")}
    assert got == {date(2026, 11, 3): 9.0, date(2026, 11, 9): 8.0}  # days from 11-01 on were replaced


def test_an_empty_answer_does_not_delete_stored_days(tmp_path):
    region, data = setup(tmp_path)
    p = daily.daily_path(data, "t", "air_temp")
    daily.write_daily(p, [DailyRow("8447930", date(2026, 11, 8), 24, 40.0, 40.0, 40.0)])
    recent.run(region, data, tmp_path / "site", NOW, SETTINGS, LATEST, {"ndbc": Fetch(), "coops": Fetch()})
    assert day_rows(data, "8447930", "air_temp")[0].mean == 40.0


def test_water_level_refetches_sixty_days_back_every_run(tmp_path):
    region, data = setup(tmp_path)
    daily.write_daily(daily.daily_path(data, "t", "water_level"), [DailyRow("8447930", date(2026, 11, 8), 24, 3.0, 3.0, 3.0)])
    hourly.write_hourly(hourly.hourly_path(data, "t", "8447930", "water_level", 2026), 2026, [None] * hourly.HOURS)
    cps = Fetch()
    recent.run(region, data, tmp_path / "site", NOW, SETTINGS, LATEST, {"ndbc": Fetch(), "coops": cps})
    assert ("8447930", "water_level", date(2026, 9, 10)) in cps.calls  # 2026-11-09 minus 60 days


def test_ndbc_is_never_asked_for_water_level(tmp_path):
    nd = Fetch()
    run_daily(tmp_path, nd, Fetch())
    assert {f for _, f, _ in nd.calls} == {"water_temp", "air_temp", "wind"}


def test_ndbc_realtime_days_are_added_and_kept_when_they_leave_the_window(tmp_path):
    region, data = setup(tmp_path)
    old = DailyRow("44007", date(2026, 9, 1), 24, 50.0, 50.0, 50.0)  # stored by an earlier run, no longer in the realtime file
    daily.write_daily(daily.daily_path(data, "t", "water_temp"), [old, DailyRow("44007", date(2026, 11, 8), 24, 41.0, 41.0, 41.0)])
    nd = Fetch({("44007", "water_temp"): [(utc(2026, 11, 8, 12), 99.0), (utc(2026, 11, 9, 12), 45.0)]})
    recent.run(region, data, tmp_path / "site", NOW, SETTINGS, LATEST, {"ndbc": nd, "coops": Fetch()})
    got = {r.date: (r.n_obs, r.mean) for r in day_rows(data, "44007", "water_temp")}
    assert got[date(2026, 9, 1)] == (24, 50.0)
    assert got[date(2026, 11, 8)] == (24, 41.0)  # the stored fuller day wins over a one-hour day
    assert got[date(2026, 11, 9)] == (1, 45.0)


def test_buoy_without_a_realtime_file_stores_nothing_and_is_not_an_error(tmp_path):
    _, data = run_daily(tmp_path, Fetch(), Fetch())
    assert day_rows(data, "44007", "water_temp") == []


def test_one_failed_fetch_keeps_that_stations_rows_and_warns(tmp_path):
    region, data = setup(tmp_path)
    daily.write_daily(daily.daily_path(data, "t", "wind"), [DailyRow("8447930", date(2026, 11, 8), 24, 3.0, 3.0, 3.0)])
    cps = Fetch({("8447930", "wind"): RuntimeError("down"), ("8454000", "wind"): [(utc(2026, 11, 9, 12), 6.0)]})
    w = recent.run(region, data, tmp_path / "site", NOW, SETTINGS, LATEST, {"ndbc": Fetch(), "coops": cps})
    assert day_rows(data, "8447930", "wind")[0].mean == 3.0
    assert day_rows(data, "8454000", "wind")[0].mean == 6.0
    assert any("8447930 wind" in x for x in w)


def test_every_fetch_to_a_source_failing_raises_and_writes_nothing(tmp_path):
    class Down(Fetch):
        def __call__(self, station, feature, begin, now):
            raise RuntimeError("down")

    region, data = setup(tmp_path)
    with pytest.raises(RuntimeError, match="daily-value fetch failed"):
        recent.run(region, data, tmp_path / "site", NOW, SETTINGS, LATEST, {"ndbc": Fetch(), "coops": Down()})
    assert not (data / "daily").exists() and not (data / "recent").exists()


def test_a_block_stops_that_source_and_writes_nothing(tmp_path):
    calls = []

    def blocked(station, feature, begin, now):
        calls.append(station)
        raise BlockedError("HTTP 429")

    region, data = setup(tmp_path)
    with pytest.raises(RuntimeError, match="daily-value fetch failed"):
        recent.run(region, data, tmp_path / "site", NOW, SETTINGS, LATEST, {"ndbc": Fetch(), "coops": blocked})
    assert calls == ["8447930"] and not (data / "daily").exists()


def test_daily_files_are_identical_on_a_rerun(tmp_path):
    cps = Fetch({("8447930", "wind"): [(utc(2026, 11, 8, 12), 10.0)]})
    region, data = setup(tmp_path)
    def run():
        recent.run(region, data, tmp_path / "site", NOW, SETTINGS, LATEST, {"ndbc": Fetch(), "coops": cps})

    run()
    first = daily.daily_path(data, "t", "wind").read_bytes()
    run()
    assert daily.daily_path(data, "t", "wind").read_bytes() == first


# ---- water level: verified hourly values replace preliminary 6-minute ones

def test_water_level_uses_verified_hours_then_6_minute_for_the_rest(tmp_path, monkeypatch):
    verified = [(utc(2026, 10, 31, 22), 1.0), (utc(2026, 10, 31, 23), 2.0)]
    six = [(utc(2026, 10, 31, 23), 9.9), (utc(2026, 11, 1, 12), 3.0), (utc(2026, 11, 1, 13), 4.0)]
    seen = {}
    monkeypatch.setattr(coops, "hourly_range", lambda st, b, e, settings, feature: verified)
    monkeypatch.setattr(coops, "water_level_6min", lambda st, b, e, settings: seen.update(begin=b) or six)
    fetch = recent.make_daily_fetchers(SETTINGS)["coops"]
    out = dict(fetch("8447930", "water_level", date(2026, 9, 10), NOW))
    assert seen["begin"] == date(2026, 10, 31)  # the 6-minute data starts on the last verified day
    assert out[utc(2026, 10, 31, 23)] == 2.0  # the verified value wins over the preliminary 9.9
    assert out[utc(2026, 11, 1, 12)] == 3.0 and out[utc(2026, 11, 1, 13)] == 4.0


def test_preliminary_days_are_replaced_when_verified_values_arrive(tmp_path, monkeypatch):
    region, data = setup(tmp_path)
    daily.write_daily(daily.daily_path(data, "t", "water_level"), [DailyRow("8447930", date(2026, 11, 1), 2, 3.5, 3.5, 3.5)])  # preliminary
    verified = [(utc(2026, 11, 1, 12), 3.0), (utc(2026, 11, 1, 13), 3.2), (utc(2026, 11, 1, 14), 3.1)]
    monkeypatch.setattr(coops, "hourly_range", lambda st, b, e, settings, feature: verified if feature == "water_level" else [])
    monkeypatch.setattr(coops, "water_level_6min", lambda st, b, e, settings: [])
    recent.run(region, data, tmp_path / "site", NOW, SETTINGS, LATEST, {"ndbc": Fetch(), "coops": recent.make_daily_fetchers(SETTINGS)["coops"]})
    row = day_rows(data, "8447930", "water_level")[0]
    assert (row.n_obs, round(row.mean, 3)) == (3, 3.1)


# ---- the start of the refresh follows the stored means

def test_refresh_starts_the_year_after_the_latest_stored_year(tmp_path):
    region, data = setup(tmp_path)
    means.write_means(data / "means" / "t.csv", [MeanRow("44007", 2024, 1, 2, 15.0)])  # the monthly job is one year behind
    cps = Fetch()
    recent.run(region, data, tmp_path / "site", NOW, SETTINGS, LATEST, {"ndbc": Fetch(), "coops": cps})
    assert ("8447930", "wind", date(2025, 1, 1)) in cps.calls


def test_refresh_start_moves_forward_when_the_monthly_job_adds_a_year(tmp_path):
    region, data = setup(tmp_path)  # means end in 2025
    cps = Fetch()
    recent.run(region, data, tmp_path / "site", NOW, SETTINGS, LATEST, {"ndbc": Fetch(), "coops": cps})
    assert ("8447930", "wind", date(2026, 1, 1)) in cps.calls
    means.write_means(data / "means" / "t.csv", [MeanRow("44007", 2026, 1, 2, 15.0)])
    cps2 = Fetch()
    recent.run(region, data, tmp_path / "site", NOW, SETTINGS, LATEST, {"ndbc": Fetch(), "coops": cps2})
    assert ("8447930", "wind", date(2027, 1, 1)) in cps2.calls


def test_stored_rows_before_the_start_are_left_alone(tmp_path):
    region, data = setup(tmp_path)
    old = DailyRow("8447930", date(2025, 6, 1), 24, 5.0, 5.0, 5.0)  # a completed year written by the monthly job
    daily.write_daily(daily.daily_path(data, "t", "wind"), [old])
    cps = Fetch({("8447930", "wind"): [(utc(2026, 11, 8, 12), 10.0)]})
    recent.run(region, data, tmp_path / "site", NOW, SETTINGS, LATEST, {"ndbc": Fetch(), "coops": cps})
    assert old in daily.read_daily(daily.daily_path(data, "t", "wind"))
    assert ("8447930", "wind", date(2026, 1, 1)) in cps.calls  # the old row is not "stored for this year"


# ---- hourly files

def test_fetched_hourly_values_are_stored_for_every_year_they_fall_in(tmp_path):
    cps = Fetch({("8447930", "wind"): [(utc(2026, 11, 8, 12), 10.0), (utc(2026, 11, 8, 13), 20.0), (utc(2023, 5, 1, 0), 99.0)]})
    _, data = run_daily(tmp_path, Fetch(), cps)
    got = hourly.read_hourly(hourly.hourly_path(data, "t", "8447930", "wind", 2026))
    i = hourly.hour_index(utc(2026, 11, 8, 12))
    assert got[i] == 10.0 and got[i + 1] == 20.0
    assert hourly.read_hourly(hourly.hourly_path(data, "t", "8447930", "wind", 2023))[hourly.hour_index(utc(2023, 5, 1, 0))] == 99.0  # every year fetched is kept


def test_a_later_run_replaces_the_hours_it_covers_and_keeps_the_others(tmp_path):
    region, data = setup(tmp_path)
    first = Fetch({("8447930", "water_level"): [(utc(2026, 11, 8, 12), 1.0), (utc(2026, 11, 8, 13), 2.0)]})
    recent.run(region, data, tmp_path / "site", NOW, SETTINGS, LATEST, {"ndbc": Fetch(), "coops": first})
    second = Fetch({("8447930", "water_level"): [(utc(2026, 11, 8, 13), 2.5), (utc(2026, 11, 8, 14), 3.0)]})  # verified value replaces the preliminary one
    recent.run(region, data, tmp_path / "site", NOW, SETTINGS, LATEST, {"ndbc": Fetch(), "coops": second})
    got = hourly.read_hourly(hourly.hourly_path(data, "t", "8447930", "water_level", 2026))
    i = hourly.hour_index(utc(2026, 11, 8, 12))
    assert got[i:i + 3] == [1.0, 2.5, 3.0]


def test_a_failed_fetch_leaves_the_hourly_file_alone_and_a_block_writes_no_hourly_file(tmp_path):
    region, data = setup(tmp_path)
    path = hourly.hourly_path(data, "t", "8447930", "wind", 2026)
    hourly.write_hourly(path, 2026, hourly.set_values(None, 2026, [(utc(2026, 11, 8, 12), 7.0)]))
    before = path.read_bytes()
    cps = Fetch({("8447930", "wind"): RuntimeError("down"), ("8454000", "wind"): [(utc(2026, 11, 9, 12), 6.0)]})
    recent.run(region, data, tmp_path / "site", NOW, SETTINGS, LATEST, {"ndbc": Fetch(), "coops": cps})
    assert path.read_bytes() == before


def test_a_station_with_daily_rows_but_no_hourly_file_for_the_year_is_fetched_from_the_start_of_the_year(tmp_path):
    region, data = setup(tmp_path)
    daily.write_daily(daily.daily_path(data, "t", "wind"), [DailyRow("8447930", date(2026, 11, 8), 24, 3.0, 3.0, 3.0)])
    cps = Fetch()
    recent.run(region, data, tmp_path / "site", NOW, SETTINGS, LATEST, {"ndbc": Fetch(), "coops": cps})
    assert ("8447930", "wind", date(2026, 1, 1)) in cps.calls  # not 7 days before the last stored day
    hourly.write_hourly(hourly.hourly_path(data, "t", "8447930", "wind", 2026), 2026, [None] * hourly.HOURS)
    cps2 = Fetch()
    recent.run(region, data, tmp_path / "site", NOW, SETTINGS, LATEST, {"ndbc": Fetch(), "coops": cps2})
    assert ("8447930", "wind", date(2026, 11, 1)) in cps2.calls  # with an hourly file it is the short window again
