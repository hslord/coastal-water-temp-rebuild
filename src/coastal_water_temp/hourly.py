"""Hourly values for the last few years: data/hourly/<region id>/<station id>_<feature>_<year>.json.

One file per station, feature and year, holding one value per hour of the year (UTC):
    {"year": 2025, "values": [v or null, ... 8760 values]}
Index 0 is January 1 00:00; February 29 is left out so every year has 8760 hours and lines up hour
for hour (the same as the daily files). Only the last `settings.hourly_years` years are kept.
"""
import json
from datetime import date
from pathlib import Path

HOURS = 365 * 24
_NON_LEAP_START = date(2001, 1, 1)


def hour_index(t):
    """0 to 8759: the hour of the year in a non-leap year; None for February 29."""
    if t.month == 2 and t.day == 29:
        return None
    return (date(2001, t.month, t.day) - _NON_LEAP_START).days * 24 + t.hour


def hourly_path(data_dir, region_id, station_id, feature, year):
    return Path(data_dir) / "hourly" / region_id / f"{station_id}_{feature}_{year}.json"


def first_year(now, years):
    """The oldest year that keeps hourly values."""
    return now.year - years + 1


def read_hourly(path):
    """The 8760 values of a file (None for a missing hour), or None if there is no file."""
    p = Path(path)
    if not p.exists():
        return None
    return json.loads(p.read_text(encoding="utf-8"))["values"]


def write_hourly(path, year, values):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"year": year, "values": values}, separators=(",", ":")), encoding="utf-8")


def set_values(existing, year, hourly):
    """The year's 8760 values with the [(utc_hour, value)] pairs of that year set (replacing what was there).

    `existing` is the stored list or None. Pairs from other years and from February 29 are ignored."""
    values = list(existing) if existing is not None else [None] * HOURS
    for t, v in hourly:
        if t.year != year:
            continue
        i = hour_index(t)
        if i is not None:
            values[i] = round(v, 2)
    return values


def prune(data_dir, region_id, now, years):
    """Delete the region's hourly files older than the window. Returns how many were deleted."""
    folder = Path(data_dir) / "hourly" / region_id
    n = 0
    if folder.exists():
        for p in folder.glob("*.json"):
            if int(p.stem.rsplit("_", 1)[1]) < first_year(now, years):
                p.unlink()
                n += 1
    return n
