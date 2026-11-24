"""Recent job (daily): update each station's latest reading and the current year's daily means, then rebuild the region page.

Reads (never writes) data/means/. Writes data/recent/<region id>.csv, the current-year rows of
data/daily/<region id>_<feature>.csv and site/<region id>.html. A failed fetch keeps what is stored;
the page blanks any reading older than the recent window in config/settings.toml.

Daily means, per station and feature (a day is a local calendar day in the region's time zone):
- Start of the refresh: January 1 of the year after the latest year in the stored means, so any
  gap between the monthly job's latest year and today is covered (it moves forward by itself when
  the monthly job adds a year; with no means stored, January 1 of the current year).
- CO-OPS: fetch from overlap_days before the last stored day from that start (from the start itself
  if none is stored, or if the current year has no hourly file yet) and replace the stored days from
  there on. Water level also refetches
  water_level_recheck_days back every run: verified hourly values, then 6-minute readings for the
  days after the last verified hour, so verified values replace preliminary ones.
- NDBC: the realtime file (45 days, one request per buoy for all features) is added to the stored
  rows; it cannot fill a gap longer than 45 days; for a day in both, the one with more observations is kept.
- Hourly values (data/hourly/): the hourly values fetched for the daily means are also set in the hourly
  files of the years in the window (settings.hourly_years), replacing the hours they cover.
A fetch that fails keeps the station's stored rows and adds a warning. If every fetch to a source
fails, or a source blocks us, nothing is written and the run raises.
"""
import sys
from collections import Counter
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

from coastal_water_temp import daily, hourly, means
from coastal_water_temp.adapters import coops, ndbc
from coastal_water_temp.adapters.errors import BlockedError
from coastal_water_temp.recent_readings import read_recent, write_recent
from coastal_water_temp.regions import load_region
from coastal_water_temp.render import build_map, render_page, write_site
from coastal_water_temp.settings import default_path, load_settings


def make_latest(settings):
    """{source name: function(station_id) -> (time, temp_f) or None}"""
    return {
        "ndbc": lambda station: ndbc.latest(station, settings),
        "coops": lambda station: coops.latest(station, settings),
    }


def make_daily_fetchers(settings):
    """{source name: function(station_id, feature, begin_date, now) -> [(utc_hour, value)]}"""
    realtime = {}  # one NDBC realtime request per buoy serves every feature

    def ndbc_fetch(station, feature, begin, now):
        if station not in realtime:
            realtime[station] = ndbc.realtime_hourly(station, settings)
        return realtime[station].get(feature, [])

    def coops_fetch(station, feature, begin, now):
        today = now.date()
        verified = coops.hourly_range(station, begin, today, settings, feature)
        if feature != "water_level":
            return verified
        # verified hourly values end weeks ago; the 6-minute readings fill the days after them
        start = verified[-1][0].date() if verified else begin
        out = dict(coops.water_level_6min(station, start, today, settings))
        out.update(verified)  # a verified value wins over a preliminary one for the same hour
        return sorted(out.items())

    return {"ndbc": ndbc_fetch, "coops": coops_fetch}


def refresh_daily(region, data_dir, now, settings, fetchers, end_year=None):
    """(rows per feature, warnings, attempts per source, failures per source, hourly values fetched); writes nothing.
    The hourly values are {(station id, feature): [(utc_hour, value)]} for the fetches that returned data.

    end_year is the latest year in the stored means; the refresh starts on January 1 after it.
    """
    tz = ZoneInfo(region.timezone)  # daily values are for local calendar days
    jan1 = date((end_year or now.year - 1) + 1, 1, 1)
    today = now.date()
    out, warnings, hourly_fetched = {}, [], {}
    attempts, failed, blocked = Counter(), Counter(), set()
    for feature in daily.FEATURES:
        rows = daily.read_daily(daily.daily_path(data_dir, region.id, feature))
        for s in region.stations:
            if feature not in {"ndbc": ndbc.FEATURES, "coops": coops.FEATURES}[s.source]:
                continue
            attempts[s.source] += 1
            if s.source in blocked:
                warnings.append(f"{s.id} {feature}: skipped, {s.source} is blocking requests")
                failed[s.source] += 1
                continue
            mine = [r for r in rows if r.station_id == s.id and r.date >= jan1]
            no_hourly = hourly.read_hourly(hourly.hourly_path(data_dir, region.id, s.id, feature, now.year)) is None
            if not mine or (no_hourly and s.source == "coops"):  # nothing stored yet for the year, or no hourly file to build on
                begin = jan1
            elif feature == "water_level":
                begin = max(jan1, today - timedelta(days=settings.water_level_recheck_days))
            else:
                begin = max(jan1, max(r.date for r in mine) - timedelta(days=settings.overlap_days))
            try:
                values = fetchers[s.source](s.id, feature, begin, now)
            except BlockedError as e:
                blocked.add(s.source)
                warnings.append(f"{s.id} {feature}: {e}")
                failed[s.source] += 1
                continue
            except (RuntimeError, ValueError, KeyError, requests.RequestException) as e:  # stored rows stay
                warnings.append(f"{s.id} {feature}: {type(e).__name__}: {e}")
                failed[s.source] += 1
                continue
            new = daily.daily_rows(s.id, values, tz)
            if s.source == "coops":  # the fetch starts at 00:00 UTC, which is the evening of the day before in local time: that day is partial
                new = [r for r in new if r.date >= begin]
            if not new:  # no data is not a reason to drop stored days
                continue
            hourly_fetched[(s.id, feature)] = values
            rows = daily.keep_fuller(rows, new) if s.source == "ndbc" else daily.replace_from(rows, s.id, begin, new)
        out[feature] = rows
    return out, warnings, attempts, failed, hourly_fetched


def run(region_path, data_dir="data", site_dir="site", now=None, settings=None, latest=None, daily_fetch=None):
    """Returns a list of warning strings (failed fetches).

    A failed fetch for some stations only adds a warning. If the fetch fails for every station of
    a source, nothing is written and RuntimeError is raised, so the run fails instead of publishing
    a stale page.
    """
    now = now or datetime.now(UTC)
    settings = settings or load_settings(default_path(region_path))
    latest = latest or make_latest(settings)
    daily_fetch = daily_fetch or make_daily_fetchers(settings)
    region = load_region(region_path, settings)
    recent_path = Path(data_dir) / "recent" / f"{region.id}.csv"
    recent = read_recent(recent_path)
    warnings = []
    blocked = set()
    failed = Counter()
    for s in region.stations:
        if s.source in blocked:
            warnings.append(f"{s.id}: skipped, {s.source} is blocking requests")
            failed[s.source] += 1
            continue
        try:
            got = latest[s.source](s.id)
        except BlockedError as e:
            blocked.add(s.source)
            warnings.append(f"{s.id}: {e}")
            failed[s.source] += 1
            continue
        except (RuntimeError, ValueError, KeyError, requests.RequestException) as e:  # the stored reading stays
            warnings.append(f"{s.id}: {type(e).__name__}: {e}")
            failed[s.source] += 1
            continue
        if got and (s.id not in recent or got[0] > recent[s.id][0]):
            recent[s.id] = got
    total = Counter(s.source for s in region.stations)
    dead = [src for src in total if failed[src] == total[src]]
    if dead:
        raise RuntimeError(f"every {', '.join(dead)} station fetch failed for {region.id}: {warnings[0]}")
    rows = means.read_means(Path(data_dir) / "means" / f"{region.id}.csv")
    end_year = max((r.year for r in rows), default=0)  # the monthly job writes only years up to the common end year
    daily_rows, daily_warnings, d_attempts, d_failed, hourly_fetched = refresh_daily(region, data_dir, now, settings, daily_fetch, end_year or None)
    warnings += daily_warnings
    dead = [src for src in d_attempts if d_failed[src] == d_attempts[src]]
    if dead:
        raise RuntimeError(f"every {', '.join(dead)} daily-value fetch failed for {region.id}: {daily_warnings[0]}")
    write_recent(recent_path, recent)
    for feature, feature_rows in daily_rows.items():
        daily.write_daily(daily.daily_path(data_dir, region.id, feature), feature_rows)
    oldest = hourly.first_year(now, settings.hourly_years)
    for (station, feature), values in hourly_fetched.items():
        for year in sorted({t.year for t, _ in values if t.year >= oldest}):
            path = hourly.hourly_path(data_dir, region.id, station, feature, year)
            hourly.write_hourly(path, year, hourly.set_values(hourly.read_hourly(path), year, values))
    write_site(site_dir, region, render_page(region, rows, end_year, recent, now, settings), settings)
    build_map(site_dir, data_dir, region, settings, now)
    return warnings


def main(argv=None):
    """Command line: cwt-recent <region file>."""
    args = sys.argv[1:] if argv is None else argv
    for w in run(args[0]):
        print("warning:", w)


if __name__ == "__main__":
    main()
