"""Hourly statistics for the map page: data/hourly_stats/<region id>/<station id>_<feature>.json.

For each hour of the year (the same 8,760-hour index as hourly.py, UTC) the normal (average), the typical
range (25th and 75th percentile) and the extremes (lowest and highest value), calculated from the
completed years' hourly values after the outlier rules (trend_data.screen_hourly). Each hour pools the
same hour of the day over `pool_days` days either side (wrapping around the year), across all years, so
a statistic rests on enough values; an hour with fewer than `min_values` values has none (null).

    {"endYear": 2025, "years": [1990, 2025], "avg": [...], "p25": [...], "p75": [...], "min": [...], "max": [...]}
"""
import json
import statistics
from pathlib import Path

from coastal_water_temp import daily, hourly, trend_data

DAYS = hourly.HOURS // 24
FIELDS = ("avg", "p25", "p75", "min", "max")


def stats_path(data_dir, region_id, station_id, feature):
    return Path(data_dir) / "hourly_stats" / region_id / f"{station_id}_{feature}.json"


def _percentile(sorted_values, p):
    idx = (len(sorted_values) - 1) * p
    lo, hi = int(idx), min(int(idx) + 1, len(sorted_values) - 1)
    return sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * (idx - lo)


def compute(arrays, pool_days, min_values):
    """The statistics for each hour from {year: 8760 values (None for missing)}."""
    out = {f: [None] * hourly.HOURS for f in FIELDS}
    year_arrays = list(arrays.values())
    for day in range(DAYS):
        for hour in range(24):
            pool = []
            for k in range(-pool_days, pool_days + 1):
                i = ((day + k) % DAYS) * 24 + hour
                pool.extend(v for v in (a[i] for a in year_arrays) if v is not None)
            if len(pool) < min_values:
                continue
            pool.sort()
            i = day * 24 + hour
            out["avg"][i] = round(statistics.fmean(pool), 2)
            out["p25"][i] = round(_percentile(pool, 0.25), 2)
            out["p75"][i] = round(_percentile(pool, 0.75), 2)
            out["min"][i] = round(pool[0], 2)
            out["max"][i] = round(pool[-1], 2)
    return out


def refresh(data_dir, region, settings, end_year):
    """Calculate the statistics of every station and feature that has hourly files through end_year, when
    the file is missing or was calculated through an earlier year. Returns the number of files written."""
    written = 0
    for feature in daily.FEATURES:
        gap = settings.screening_daily_max_gap.get(feature)
        spike = settings.screening_hourly_spike_gap.get(feature)
        rows = daily.read_daily(daily.daily_path(data_dir, region.id, feature))
        limits = trend_data.day_limits(rows, settings.screening_min_years) if gap is not None else {}
        for s in region.stations:
            years = [y for y in hourly.years_with_files(data_dir, region.id, s.id, feature) if y <= end_year]
            if not years:
                continue
            path = stats_path(data_dir, region.id, s.id, feature)
            if path.exists() and json.loads(path.read_text(encoding="utf-8")).get("endYear", 0) >= end_year:
                continue
            arrays = {}
            for y in years:
                values = hourly.read_hourly(hourly.hourly_path(data_dir, region.id, s.id, feature, y))
                arrays[y] = trend_data.screen_hourly(values, s.id, limits, gap, spike)
            stats = compute(arrays, settings.hourly_stats_pool_days, settings.hourly_stats_min_values)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps({"endYear": end_year, "years": [years[0], years[-1]], **stats}, separators=(",", ":")), encoding="utf-8")
            written += 1
    return written
