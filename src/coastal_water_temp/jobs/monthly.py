"""Monthly job: extend the monthly and daily means with newly completed years, then rebuild the page.

Fetches all four features (daily.FEATURES) once and writes both the monthly means
(data/means/) and the daily means (data/daily/) from the same hourly data. Only water
temperature is shown on the page. A station that does not measure a feature gets no rows for it.
Daily rows of years after the end year (written by the recent job) are kept.
Hourly values (data/hourly/) are kept for every year with data: this job writes each year it fetches and
fetches a completed year whose file is missing (from the station's first year in the monthly means); the
recent job keeps the current year. It then calculates the hourly normal, typical range and extremes
(data/hourly_stats/) when a new year completes or the file is missing.

Rules: completed years only; a year enters the means only when both sources
have data for it (a source "has" a year when one of its stations with a recent reading has data
for it; the windows are in config/settings.toml); only station-years after a station's last stored year are fetched, and a
station with no rows starts at its source's first year. The means CSV is written once, after all
fetching succeeded, so a block leaves the stored means unchanged and a rerun resumes from the cache.
"""
import sys
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from coastal_water_temp import daily, hourly, hourly_stats, means
from coastal_water_temp.adapters import coops, ndbc
from coastal_water_temp.recent_readings import read_recent
from coastal_water_temp.regions import load_region
from coastal_water_temp.render import build_map, render_page, write_site
from coastal_water_temp.settings import default_path, load_settings


def make_fetchers(settings, cache_dir):
    return {
        "ndbc": lambda station, year, feature="water_temp": ndbc.hourly_history(
            station, year, settings, cache_dir=Path(cache_dir) / "ndbc", feature=feature),
        "coops": lambda station, year, feature="water_temp": coops.hourly_history(
            station, year, settings, cache_dir=Path(cache_dir) / "coops", feature=feature),
    }


def common_end_year(region, recent, now, fetch, settings, stored_end):
    """Latest completed year that every source in the region has data for, looking only forward.

    The search covers the years after stored_end (the latest year already stored) up to the last
    completed year; with nothing stored it starts at each source's first year in the settings. If
    no year in that range has data for every source, the stored end year stays (an error if
    nothing is stored).
    """
    active = {}
    for s in region.stations:
        r = recent.get(s.id)
        if r and now - r[0] <= settings.active_window:
            active.setdefault(s.source, []).append(s.id)
    sources = {s.source for s in region.stations}
    missing = sources - set(active)
    if missing:
        raise RuntimeError(f"no station with a recent reading for: {sorted(missing)}; run the recent job first")
    last_completed = now.year - 1
    available = {}
    for src in sources:
        start = settings.first_year[src] if stored_end is None else stored_end + 1
        available[src] = {y for y in range(start, last_completed + 1)
                          if any(fetch[src](st, y) for st in active[src])}
    common = set.intersection(*available.values())
    if common:
        return max(common)
    if stored_end is None:
        raise RuntimeError("no completed year has data for every source")
    return stored_end


def run(region_path, data_dir="data", cache_dir="cache", site_dir="site", now=None, settings=None, fetch=None):
    now = now or datetime.now(UTC)
    settings = settings or load_settings(default_path(region_path))
    fetch = fetch or make_fetchers(settings, cache_dir)
    region = load_region(region_path, settings)
    tz = ZoneInfo(region.timezone)  # daily values are for local calendar days
    recent = read_recent(Path(data_dir) / "recent" / f"{region.id}.csv")
    water_temp_rows = means.read_means(means.means_path(data_dir, region.id))
    stored_end = max((r.year for r in water_temp_rows), default=None)
    end_year = common_end_year(region, recent, now, fetch, settings, stored_end)
    supported = {"ndbc": ndbc.FEATURES, "coops": coops.FEATURES}
    results = {}  # feature -> (monthly rows, daily rows), written after all fetching succeeded
    hourly_out = {}  # (station, feature, year) -> 8760 hourly values, written after all fetching succeeded
    n_new = 0
    for feature in daily.FEATURES:
        rows = means.read_means(means.means_path(data_dir, region.id, feature))
        drows = daily.read_daily(daily.daily_path(data_dir, region.id, feature))
        new, dnew, fetched = [], [], set()
        for s in region.stations:
            if feature not in supported[s.source]:
                continue
            # A year is fetched (once, for both files) when it is new to the monthly means, or when the
            # means have it but the daily file has no rows for it yet (a backfill of the daily file).
            last_m = max((r.year for r in rows if r.station_id == s.id), default=None)
            start_m = settings.first_year[s.source] if last_m is None else last_m + 1
            means_years = {r.year for r in rows if r.station_id == s.id}
            daily_years = {r.date.year for r in drows if r.station_id == s.id}
            # a completed year from the station's first year with data on whose hourly file is missing (years
            # before the station's first year are not asked for again)
            hourly_missing = {y for y in range(min(means_years, default=end_year + 1), end_year + 1)
                              if hourly.read_hourly(hourly.hourly_path(data_dir, region.id, s.id, feature, y)) is None}
            years = set(range(start_m, end_year + 1)) | {y for y in means_years if y not in daily_years} | hourly_missing
            for year in sorted(years):
                values = fetch[s.source](s.id, year, feature)
                if values:  # a station that does not measure the feature, or a year with no data, gets no file
                    hourly_out[(s.id, feature, year)] = hourly.set_values(None, year, values)
                if year < start_m and year in daily_years:  # only the hourly file is missing: the daily rows are done
                    continue
                drows_year = daily.daily_rows(s.id, values, tz)
                if year >= start_m:
                    new += means.monthly_rows(s.id, values)
                else:  # backfill only: a reading stamped in the previous year counts only if that year is fetched too
                    drows_year = [r for r in drows_year if (s.id, r.date.year) in fetched or r.date.year == year]
                dnew += drows_year
                fetched.add((s.id, year))
        rows = means.merge_duplicates([r for r in rows if r.year <= end_year] + new)
        # a fetched station-year replaces the daily rows the recent job stored for it
        kept = [r for r in drows if (r.station_id, r.date.year) not in fetched]
        results[feature] = (rows, daily.merge_duplicates(kept + dnew))
        n_new += len(new)
    for feature, (rows, drows) in results.items():
        means.write_means(means.means_path(data_dir, region.id, feature), rows)
        daily.write_daily(daily.daily_path(data_dir, region.id, feature), drows)
    for (station, feature, year), values in hourly_out.items():
        hourly.write_hourly(hourly.hourly_path(data_dir, region.id, station, feature, year), year, values)
    hourly_stats.refresh(data_dir, region, settings, end_year)  # the hourly normal, typical range and extremes
    write_site(site_dir, region, render_page(region, results["water_temp"][0], end_year, recent, now, settings), settings)
    build_map(site_dir, data_dir, region, settings)
    return end_year, n_new


def main(argv=None):
    """Command line: cwt-monthly <region file>."""
    args = sys.argv[1:] if argv is None else argv
    year, n = run(args[0])
    print(f"means and daily means through {year}; {n} new station-month rows")


if __name__ == "__main__":
    main()
