"""Daily means: per station and day rows, for each feature."""
import csv
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from pathlib import Path

FIELDS = ("station_id", "date", "n_obs", "mean")

# The features stored per region: water temperature and air temperature in °F, wind speed in
# knots, observed water level in feet (MLLW). The names match the cache folders.
FEATURES = ("water_temp", "air_temp", "wind", "water_level")


@dataclass(frozen=True)
class DailyRow:
    station_id: str
    date: date
    n_obs: int
    mean: float


def daily_path(data_dir, region_id, feature):
    """Where a region's daily means for one feature are stored."""
    return Path(data_dir) / "daily" / f"{region_id}_{feature}.csv"


def daily_rows(station_id, hourly):
    """Group [(utc_hour, value)] into one DailyRow per UTC day that has a value."""
    groups = defaultdict(list)
    for t, v in hourly:
        groups[t.date()].append(v)
    return [DailyRow(station_id, d, len(v), sum(v) / len(v)) for d, v in sorted(groups.items())]


def read_daily(path):
    p = Path(path)
    if not p.exists():
        return []
    with p.open(newline="") as f:
        return [DailyRow(r["station_id"], date.fromisoformat(r["date"]), int(r["n_obs"]), float(r["mean"]))
                for r in csv.DictReader(f)]


def write_daily(path, rows):
    """Write rows sorted by station and date, so unchanged input gives an identical file."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(FIELDS)
        for r in sorted(rows, key=lambda r: (r.station_id, r.date)):
            w.writerow([r.station_id, r.date.isoformat(), r.n_obs, f"{r.mean:.3f}"])


def merge_duplicates(rows):
    """One row per (station, date): rows with the same key are combined, weighted by n_obs.

    Happens when a yearly file holds a reading stamped in the previous year (for example NDBC
    2009 files hold 2008-12-31 23:50).
    """
    groups = defaultdict(list)
    for r in rows:
        groups[(r.station_id, r.date)].append(r)
    out = []
    for (s, d), g in groups.items():
        n = sum(r.n_obs for r in g)
        out.append(g[0] if len(g) == 1 else DailyRow(s, d, n, sum(r.mean * r.n_obs for r in g) / n))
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
