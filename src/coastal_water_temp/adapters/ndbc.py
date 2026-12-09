"""NDBC adapter: realtime file for `latest`, yearly stdmet files for `hourly_history`.

Formats verified against tests/fixtures. Requests are serial with the pause set in
config/settings.toml, and HTTP 403 or 429 raises BlockedError.
"""
import gzip
import time
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

import requests

from coastal_water_temp.adapters.errors import BlockedError
from coastal_water_temp.adapters.retry import with_retry

_last_request = [0.0]


def _make_get(settings):
    """HTTP GET that waits the source's minimum interval between requests."""
    source = settings.sources["ndbc"]

    def get(url):
        def call():
            wait = source.min_interval_seconds - (time.monotonic() - _last_request[0])
            if wait > 0:
                time.sleep(wait)
            _last_request[0] = time.monotonic()
            return requests.get(url, headers={"User-Agent": settings.user_agent}, timeout=settings.timeout_seconds)

        return with_retry(call, settings.retry_pauses)

    return get


def realtime_url(station_id, settings):
    """The realtime file is named with the station ID in capitals (BUZM3.txt); a lowercase name is a 404."""
    return f"{settings.sources['ndbc'].base_url}/data/realtime2/{station_id.upper()}.txt"


def history_url(station_id, year, settings):
    """The yearly files are named with the station ID in lowercase (buzm3h2020.txt.gz); capitals are a 404.
    Numeric buoy IDs such as 44013 are the same either way."""
    return f"{settings.sources['ndbc'].base_url}/data/historical/stdmet/{station_id.lower()}h{year}.txt.gz"


def c_to_f(c):
    return c * 9 / 5 + 32


def ms_to_knots(ms):
    return ms * 1.944


# Per feature: the column, its missing-value marker in the yearly files (docs/data_report.md) and
# the conversion to the unit used in the data (°F, knots). NDBC has no water level.
FEATURES = {
    "water_temp": ("WTMP", 999.0, c_to_f),
    "air_temp": ("ATMP", 999.0, c_to_f),
    "wind": ("WSPD", 99.0, ms_to_knots),
}


def parse(text, column="WTMP", missing=999.0):
    """Yield (utc_datetime, value) for rows with a valid value in the column, as it is in the file
    (°C for WTMP and ATMP, m/s for WSPD). Columns are found by header name.

    Layouts seen in real files (tests/fixtures): header plus units line (2024, realtime); header
    only, no `#`, no units line (44005 for 1979, 1999, 2004); 2-digit year values (1979, 1998; the 2024 header also says YY but has 4 digits);
    no `mm` column (1979 to 2004), read as minute 0.
    """
    lines = text.splitlines()
    cols = lines[0].lstrip("#").split()
    year_col = "YYYY" if "YYYY" in cols else "YY"
    for need in (year_col, "MM", "DD", "hh", column):
        if need not in cols:
            raise ValueError(f"unsupported NDBC format: no {need} column in {cols}")
    i = {name: cols.index(name) for name in (year_col, "MM", "DD", "hh", column)}
    i_min = cols.index("mm") if "mm" in cols else None
    for ln in lines[1:]:
        f = ln.split()
        if not f or not f[0].isdigit() or f[i[column]] == "MM" or float(f[i[column]]) == missing:
            continue
        year = int(f[i[year_col]])
        if year < 100:  # 2-digit years; the header says YY even when the values have 4 digits
            year += 1900
        minute = int(f[i_min]) if i_min is not None else 0
        yield datetime(year, int(f[i["MM"]]), int(f[i["DD"]]), int(f[i["hh"]]), minute, tzinfo=UTC), float(f[i[column]])


def latest(station_id, settings, get=None):
    """(observation_time_utc, temp_f) of the newest valid reading, or None if there is none.

    No realtime file (HTTP 404, as for 44005 and 44018) means no reading. Other failures raise.
    """
    get = get or _make_get(settings)
    r = get(realtime_url(station_id, settings))
    if r.status_code == 404:
        return None
    if r.status_code in (403, 429):
        raise BlockedError(f"NDBC realtime {station_id}: HTTP {r.status_code}")
    if r.status_code != 200:
        raise RuntimeError(f"NDBC realtime {station_id}: HTTP {r.status_code}")
    rows = list(parse(r.text))
    if not rows:
        return None
    t, c = max(rows)
    return t, c_to_f(c)


def hourly_history(station_id, year, settings, get=None, cache_dir=None, feature="water_temp"):
    """[(utc_hour, value)] for the year: °F for water_temp and air_temp, knots for wind. A clock hour
    counts if it has at least one valid reading; its value is the mean of the valid readings in that
    hour. A missing file (HTTP 404) gives []. Other failures raise. With cache_dir, a downloaded
    file is kept as ndbc_<station>_<year>.txt.gz and reused (one file serves every feature); a 404
    is not cached.
    """
    path = Path(cache_dir) / f"ndbc_{station_id}_{year}.txt.gz" if cache_dir else None
    if path and path.exists():
        raw = path.read_bytes()
    else:
        get = get or _make_get(settings)
        r = get(history_url(station_id, year, settings))
        if r.status_code == 404:
            return []
        if r.status_code in (403, 429):
            raise BlockedError(f"NDBC history {station_id} {year}: HTTP {r.status_code}")
        if r.status_code != 200:
            raise RuntimeError(f"NDBC history {station_id} {year}: HTTP {r.status_code}")
        raw = r.content
        if path:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
    return _hourly(gzip.decompress(raw).decode("utf-8"), feature)


def _hourly(text, feature):
    """[(utc_hour, value)]: the mean of the valid readings in each clock hour, in the feature's unit."""
    column, missing, convert = FEATURES[feature]
    by_hour = defaultdict(list)
    for t, v in parse(text, column, missing):
        by_hour[t.replace(minute=0)].append(v)
    return [(h, convert(sum(v) / len(v))) for h, v in sorted(by_hour.items())]


def realtime_hourly(station_id, settings, get=None):
    """{feature: [(utc_hour, value)]} from the realtime file (last 45 days), one request for all features.

    No realtime file (HTTP 404, as for 44005 and 44018) gives {}. Other failures raise. The hour
    of the newest readings can be incomplete.
    """
    get = get or _make_get(settings)
    r = get(realtime_url(station_id, settings))
    if r.status_code == 404:
        return {}
    if r.status_code in (403, 429):
        raise BlockedError(f"NDBC realtime {station_id}: HTTP {r.status_code}")
    if r.status_code != 200:
        raise RuntimeError(f"NDBC realtime {station_id}: HTTP {r.status_code}")
    return {f: _hourly(r.text, f) for f in FEATURES}
