"""CO-OPS adapter: `date=latest` for `latest`, hourly year requests for `hourly_history`.

Formats and limits verified against tests/fixtures. Access rules: serial requests with the pause
set in config/settings.toml, and stop on HTTP 403 or 429.
"""
import json
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import requests

from coastal_water_temp.adapters.errors import BlockedError
from coastal_water_temp.adapters.retry import with_retry

_last_request = [0.0]

# Per feature: the request parameters and the response field that holds the value. Verified in
# docs/data_report.md. With units=english, wind is knots and water level is feet above the
# datum; hourly_height takes no interval and needs a datum, the other products take interval=h.
FEATURES = {
    "water_temp": ({"interval": "h"}, "v"),
    "air_temp": ({"product": "air_temperature", "interval": "h"}, "v"),
    "wind": ({"product": "wind", "interval": "h"}, "s"),
    "water_level": ({"product": "hourly_height", "datum": "MLLW"}, "v"),
}


def _make_get(settings):
    """HTTP GET that waits the source's minimum interval between requests."""
    source = settings.sources["coops"]

    def get(params):
        q = {"product": "water_temperature", "units": "english", "time_zone": "gmt", "format": "json", **params}

        def call():
            wait = source.min_interval_seconds - (time.monotonic() - _last_request[0])
            if wait > 0:
                time.sleep(wait)
            _last_request[0] = time.monotonic()
            return requests.get(source.base_url, params=q, headers={"User-Agent": settings.user_agent},
                                timeout=settings.timeout_seconds)

        return with_retry(call, settings.retry_pauses)

    return get


def _json(resp, what, settings):
    """Parsed body, or None for the 'no data' answer. 403/429 raise BlockedError; other problems raise."""
    if resp.status_code in (403, 429):
        raise BlockedError(f"CO-OPS {what}: HTTP {resp.status_code}")
    if resp.status_code != 200:
        raise RuntimeError(f"CO-OPS {what}: HTTP {resp.status_code}")
    body = json.loads(resp.text)
    if "error" in body:
        if settings.sources["coops"].no_data_message in body["error"].get("message", ""):
            return None
        raise RuntimeError(f"CO-OPS {what}: {body['error']}")
    return body


def _time(s):
    return datetime.strptime(s, "%Y-%m-%d %H:%M").replace(tzinfo=UTC)


def latest(station_id, settings, get=None):
    """(observation_time_utc, temp_f) of the latest reading, or None if there is none."""
    get = get or _make_get(settings)
    body = _json(get({"station": station_id, "date": "latest"}), f"latest {station_id}", settings)
    if body is None:
        return None
    rows = [r for r in body["data"] if r["v"] != ""]
    if not rows:
        return None
    r = rows[-1]
    return _time(r["t"]), float(r["v"])


def hourly_history(station_id, year, settings, get=None, cache_dir=None, feature="water_temp"):
    """[(utc_hour, value)] valid hourly values of the feature for the year; blank values are dropped.

    Units: water_temp and air_temp °F, wind knots (steady speed), water_level feet (MLLW).
    With cache_dir, a response that has data is saved as
    <cache_dir>/<feature>/co_<feature>_<station>_<year>.json and reused, so a rerun after a block
    does not refetch. 'No data' answers are not cached.
    """
    params, field = FEATURES[feature]
    path = Path(cache_dir) / feature / f"co_{feature}_{station_id}_{year}.json" if cache_dir else None
    if path and path.exists():
        body = json.loads(path.read_text())
    else:
        get = get or _make_get(settings)
        resp = get({"station": station_id, **params, "begin_date": f"{year}0101", "end_date": f"{year}1231"})
        body = _json(resp, f"{feature} history {station_id} {year}", settings)
        if body is None:
            return []
        if path:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(resp.text)
    return [(_time(r["t"]), float(r[field])) for r in body["data"] if r[field] != ""]


HOURLY_REQUEST_DAYS = 365  # the longest range one hourly request allows (docs/decisions.md, 2026-11-09)


def hourly_range(station_id, begin, end, settings, feature, get=None):
    """[(utc_hour, value)] for the feature from date begin to date end (inclusive), not cached.

    Same fields and units as hourly_history. A range longer than 365 days is split into several
    requests. A 'no data' answer gives no rows for that part.
    """
    params, field = FEATURES[feature]
    get = get or _make_get(settings)
    out = []
    day = begin
    while day <= end:
        last = min(day + timedelta(days=HOURLY_REQUEST_DAYS - 1), end)
        q = {"station": station_id, **params, "begin_date": f"{day:%Y%m%d}", "end_date": f"{last:%Y%m%d}"}
        body = _json(get(q), f"{feature} {station_id} {day} to {last}", settings)
        if body is not None:
            out += [(_time(r["t"]), float(r[field])) for r in body["data"] if r[field] != ""]
        day = last + timedelta(days=1)
    return out


SIX_MINUTE_DAYS = 31  # the longest range one 6-minute request allows (docs/data_report.md)


def water_level_6min(station_id, begin, end, settings, get=None):
    """[(utc_hour, feet)] from the 6-minute water level (preliminary) from date begin to date end.

    Each hour's value is the reading at minute :00, which equals the verified hourly_height value
    (docs/data_report.md). One request per 31 days.
    """
    get = get or _make_get(settings)
    out = {}
    day = begin
    while day <= end:
        last = min(day + timedelta(days=SIX_MINUTE_DAYS - 1), end)
        q = {"station": station_id, "product": "water_level", "datum": "MLLW",
             "begin_date": f"{day:%Y%m%d}", "end_date": f"{last:%Y%m%d}"}
        body = _json(get(q), f"6-minute water level {station_id} {day} to {last}", settings)
        for r in (body or {"data": []})["data"]:
            if r["v"] != "" and r["t"].endswith(":00"):
                out[_time(r["t"])] = float(r["v"])
        day = last + timedelta(days=1)
    return sorted(out.items())
