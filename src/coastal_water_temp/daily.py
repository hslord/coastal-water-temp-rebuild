"""Daily means: per station and day rows, for each feature."""
import csv
import statistics
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from pathlib import Path

FIELDS = ("station_id", "date", "n_obs", "mean", "min", "max")

# The features stored per region: water temperature and air temperature in °F, wind speed in
# knots, observed water level in feet (MLLW). The names match the cache folders.
FEATURES = ("water_temp", "air_temp", "wind", "water_level")


@dataclass(frozen=True)
class DailyRow:
    station_id: str
    date: date
    n_obs: int
    mean: float
    min: float
    max: float


def daily_path(data_dir, region_id, feature):
    """Where a region's daily means for one feature are stored."""
    return Path(data_dir) / "daily" / f"{region_id}_{feature}.csv"


def daily_rows(station_id, hourly, tz=None):
    """Group [(utc_hour, value)] into one DailyRow per calendar day that has a value: the mean, lowest and
    highest of that day's hourly values. A day is a day in the time zone `tz` (a ZoneInfo, the region's
    time zone, so a day runs from local midnight to local midnight and has 23 or 25 hours when the clocks
    change); with no tz it is a UTC day.

    The hours of one UTC year fall in two local years at the ends: the evening of December 31 local time
    is in the next UTC year's data. merge_duplicates joins the two partial days."""
    groups = defaultdict(list)
    for t, v in hourly:
        groups[(t.astimezone(tz) if tz else t).date()].append(v)
    return [DailyRow(station_id, d, len(v), sum(v) / len(v), min(v), max(v)) for d, v in sorted(groups.items())]


def read_daily(path):
    """The rows in the file. A missing file, or an older one without the min and max columns, gives
    no rows, so the jobs rebuild it."""
    p = Path(path)
    if not p.exists():
        return []
    with p.open(newline="") as f:
        reader = csv.DictReader(f)
        if tuple(reader.fieldnames or ()) != FIELDS:
            return []
        return [DailyRow(r["station_id"], date.fromisoformat(r["date"]), int(r["n_obs"]), float(r["mean"]),
                         float(r["min"]), float(r["max"])) for r in reader]


def write_daily(path, rows):
    """Write rows sorted by station and date, so unchanged input gives an identical file."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(FIELDS)
        for r in sorted(rows, key=lambda r: (r.station_id, r.date)):
            w.writerow([r.station_id, r.date.isoformat(), r.n_obs, f"{r.mean:.3f}", f"{r.min:.3f}", f"{r.max:.3f}"])


def merge_duplicates(rows):
    """One row per (station, date): rows with the same key are combined: the mean weighted by n_obs,
    the lowest of the lows and the highest of the highs.

    Happens when a yearly file holds a reading stamped in the previous year (for example NDBC
    2009 files hold 2008-12-31 23:50).
    """
    groups = defaultdict(list)
    for r in rows:
        groups[(r.station_id, r.date)].append(r)
    out = []
    for (s, d), g in groups.items():
        n = sum(r.n_obs for r in g)
        out.append(g[0] if len(g) == 1 else DailyRow(s, d, n, sum(r.mean * r.n_obs for r in g) / n,
                                                     min(r.min for r in g), max(r.max for r in g)))
    return out


def replace_from(rows, station_id, begin, new):
    """rows with the station's days on or after begin replaced by new (its freshly fetched days)."""
    return [r for r in rows if r.station_id != station_id or r.date < begin] + list(new)


def keep_fuller(rows, new):
    """rows plus new, with one row per (station, date): the one with more observations wins.

    For the NDBC realtime file, whose first day is cut off at the start of its 45-day window and
    whose last day is still filling, so a stored fuller day must not be replaced by a partial one.
    """
    best = {}
    for r in list(rows) + list(new):
        k = (r.station_id, r.date)
        if k not in best or r.n_obs > best[k].n_obs:
            best[k] = r
    return list(best.values())


def screen(rows, max_gap, min_years):
    """The set of (station_id, date, stat) values to leave out of the charts.

    Same rule as the monthly means (means.screen): for each station and calendar day, a day's mean,
    lowest or highest value is left out when it is max_gap or more from the station's median of
    that statistic for the same calendar day across the years, for stations with at least
    min_years years of that day. The stored rows are never changed.
    """
    by_day = defaultdict(list)
    for r in rows:
        by_day[(r.station_id, r.date.month, r.date.day)].append(r)
    out = set()
    for group in by_day.values():
        if len(group) < min_years:
            continue
        for stat in ("mean", "min", "max"):
            median = statistics.median(getattr(r, stat) for r in group)
            out.update((r.station_id, r.date, stat) for r in group if abs(getattr(r, stat) - median) >= max_gap)
    return out
