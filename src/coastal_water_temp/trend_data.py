"""Per-station data files for the map page: site/data/<region id>/<station id>_<feature>.json.

Each file holds one value per day for every calendar year the station has data for, so the page can
draw the trend lines without loading the whole daily CSV. There is one set of years for each daily
statistic (the mean, lowest and highest of the day's hourly values):
    {"unit": "°F", "stats": {"mean": {"2025": [v or null, ... 365 values], ...}, "min": {...}, "max": {...}},
     "glance": {"2025": {"recent", "baseline", "diff", "coverage", "end"}, ...}}
"glance" is the at-a-glance comparison (glance.py) for each year, with its windows ending on that year's last day with data.
Index 0 is January 1; February 29 is left out so every year has 365 days and lines up day for day.

The hourly files of the last few years (hourly.py) are copied to site/data/<region id>/hourly/ with the
outlier rules applied to the hourly values (screen_hourly).
"""
import json
import statistics
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

from coastal_water_temp import daily, glance, hourly

DAYS = 365
_NON_LEAP_START = date(2001, 1, 1)


def day_index(d):
    """0 to 364: the day of the year in a non-leap year; None for February 29."""
    if d.month == 2 and d.day == 29:
        return None
    return (date(2001, d.month, d.day) - _NON_LEAP_START).days


STATS = ("mean", "min", "max")


def station_years(rows, stat="mean", excluded=frozenset()):
    """{year: [365 values or None]} of one daily statistic (mean, min or max) from one station's DailyRows.

    A value in `excluded` ({(station_id, date, stat)}, from daily.screen) is left out (None)."""
    years = defaultdict(lambda: [None] * DAYS)
    for r in rows:
        i = day_index(r.date)
        if i is None:
            continue
        values = years[r.date.year]  # a year with data always has its array, even if every value is left out
        if (r.station_id, r.date, stat) not in excluded:
            values[i] = round(getattr(r, stat), 2)
    return dict(sorted(years.items()))


_DAY_MONTH_DAY = [((date(2001, 1, 1) + timedelta(days=i)).month, (date(2001, 1, 1) + timedelta(days=i)).day) for i in range(DAYS)]


def day_limits(rows, min_years):
    """{(station_id, month, day): (median daily low, median daily high)} for days with at least min_years years."""
    by_day = defaultdict(list)
    for r in rows:
        by_day[(r.station_id, r.date.month, r.date.day)].append(r)
    return {k: (statistics.median(r.min for r in g), statistics.median(r.max for r in g))
            for k, g in by_day.items() if len(g) >= min_years}


def spike_deviations(values):
    """For each hour, how far it is from the average of the hour before and after (None if either is missing)."""
    dev = [None] * len(values)
    for i in range(1, len(values) - 1):
        v, before, after = values[i], values[i - 1], values[i + 1]
        if v is not None and before is not None and after is not None:
            dev[i] = abs(v - (before + after) / 2)
    return dev


def screen_hourly(values, station_id, limits, gap, spike_gap=None):
    """The year's hourly values with outliers set to None. Two rules, either of which can be off (None):

    1. The same rule as the daily values (gap): a value is left out when it is above the station's median
       daily high for that calendar day by `gap` or more, or below its median daily low by `gap` or more
       (days with too few years are not screened).
    2. A single bad reading (spike_gap): a value is left out when it differs from the average of the hour
       before and the hour after by `spike_gap` or more and by more than either neighbour does (a bad
       reading also pulls its neighbours' averages, so only the hour that stands out most is left out).
       Both neighbours must be present, so a run of two or more bad hours is not reliably caught.

    The stored values are not changed."""
    out = list(values)
    dev = spike_deviations(values) if spike_gap is not None else None
    for i, v in enumerate(values):
        if v is None:
            continue
        if gap is not None:
            month, day = _DAY_MONTH_DAY[i // 24]
            lim = limits.get((station_id, month, day))
            if lim and (v >= lim[1] + gap or v <= lim[0] - gap):
                out[i] = None
                continue
        if dev is not None and dev[i] is not None and dev[i] >= spike_gap:
            before, after = dev[i - 1] or 0.0, dev[i + 1] or 0.0
            if dev[i] >= before and dev[i] > after:
                out[i] = None
    return out


def write_trend_data(site_dir, data_dir, region, settings):
    """Write one JSON file per station and feature that has daily rows.

    Features with a gap in settings.screening_daily_max_gap have outlier values left out first (daily.screen);
    hourly values also get the spike rule (settings.screening_hourly_spike_gap).
    Hourly files are copied the same way. Returns {station id: {"since": "YYYY-MM" of the first daily row of any feature, "features": [features with a file],
    "hourly": {feature: [years with an hourly file]}, "hourlyStats": [features with hourly statistics]}}, which the map page uses to know what to load."""
    out = Path(site_dir) / "data" / region.id
    available = defaultdict(lambda: {"features": [], "hourly": {}})
    for feature in daily.FEATURES:
        by_station = defaultdict(list)
        rows = daily.read_daily(daily.daily_path(data_dir, region.id, feature))
        for r in rows:
            by_station[r.station_id].append(r)
        gap = settings.screening_daily_max_gap.get(feature)
        excluded = daily.screen(rows, gap, settings.screening_min_years) if gap is not None else frozenset()
        limits = day_limits(rows, settings.screening_min_years) if gap is not None else {}
        spike_gap = settings.screening_hourly_spike_gap.get(feature)
        for s in region.stations:
            if s.id not in by_station:
                continue
            out.mkdir(parents=True, exist_ok=True)
            first = f"{min(r.date for r in by_station[s.id]):%Y-%m}"  # the month of the station's first daily row, for any feature
            available[s.id]["since"] = min(first, available[s.id].get("since", first))
            stats = {stat: {str(y): v for y, v in station_years(by_station[s.id], stat, excluded).items()} for stat in STATS}
            stat = settings.glance_statistic[feature]
            values = {r.date: getattr(r, stat) for r in by_station[s.id] if (r.station_id, r.date, stat) not in excluded}
            payload = {"unit": settings.features[feature].unit, "stats": stats, "glance": glance.year_glances(values, settings)}
            (out / f"{s.id}_{feature}.json").write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
            available[s.id]["features"].append(feature)
            stats_file = Path(data_dir) / "hourly_stats" / region.id / f"{s.id}_{feature}.json"
            if stats_file.exists():  # the hourly normal, typical range and extremes (hourly_stats.py), copied as they are
                (out / "hourly_stats").mkdir(parents=True, exist_ok=True)
                (out / "hourly_stats" / stats_file.name).write_text(stats_file.read_text(encoding="utf-8"), encoding="utf-8")
                available[s.id]["hourlyStats"] = available[s.id].get("hourlyStats", []) + [feature]
            for year in hourly.years_with_files(data_dir, region.id, s.id, feature):
                values = hourly.read_hourly(hourly.hourly_path(data_dir, region.id, s.id, feature, year))
                values = screen_hourly(values, s.id, limits, gap, spike_gap)
                hourly.write_hourly(out / "hourly" / f"{s.id}_{feature}_{year}.json", year, values)
                available[s.id]["hourly"].setdefault(feature, []).append(year)
    return dict(available)
