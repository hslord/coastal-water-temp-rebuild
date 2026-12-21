"""At a glance: how the last 12 months compare with the 10 years before, for the map page.

For each station and feature, the average of the daily values over the last 365 days (the recent year)
is compared with the average over the 3,650 days before that (the baseline); both lengths are settings. The daily value is the
day's mean for water temperature, air temperature and wind speed, and the day's highest hourly value
for water level (the daily high tide). The window lengths, the daily value for each feature and the coverage rule are in settings (config/settings.toml,
glance section). The windows end on the latest day with data in the region for
that feature, so a station that stopped reporting has little data in the recent year and drops out.

A station gets numbers for a feature only when both windows have data on at least
settings.glance_min_coverage of their days. Its "coverage" is the lower of the two windows' shares; the page
labels the numbers "partial data" when that is under settings.by_year_min_coverage. Days left out by the chart screening (daily.screen) are
left out here too, so the page's numbers and charts agree. The region's numbers average the stations
that qualify (each station's recent and baseline averages), so the region difference is the average of
the stations' own differences.
"""
from collections import defaultdict
from datetime import timedelta

from coastal_water_temp import daily


def _average(values, first, last):
    """(the average of the {date: value} values from first to last, the share of those days with a value)."""
    days = (last - first).days + 1
    found = [values[d] for d in (first + timedelta(days=i) for i in range(days)) if d in values]
    if not found:
        return None, 0.0
    return sum(found) / len(found), len(found) / days


def station_glance(values, end, settings):
    """{"recent", "baseline", "diff", "coverage"} for one station's {date: daily value}, with windows ending on
    `end` (their lengths and the minimum coverage are in settings, glance section); None when either window has
    data on under the minimum share of its days."""
    recent_first = end - timedelta(days=settings.glance_recent_days - 1)
    baseline_last = recent_first - timedelta(days=1)
    baseline_first = baseline_last - timedelta(days=settings.glance_baseline_days - 1)
    recent, recent_share = _average(values, recent_first, end)
    baseline, baseline_share = _average(values, baseline_first, baseline_last)
    coverage = min(recent_share, baseline_share)
    if coverage < settings.glance_min_coverage or coverage == 0:
        return None
    return {"recent": round(recent, 2), "baseline": round(baseline, 2), "diff": round(recent - baseline, 2),
            "coverage": round(coverage, 2)}


def year_glances(values, settings):
    """{year: station_glance with "end"} for one station's {date: daily value}: for each year with data, the
    windows end on that year's last day with data, so the chart pop-up can follow its Year setting. Years
    without enough data are left out."""
    last = {}
    for d in values:
        if d > last.get(d.year, d):
            last[d.year] = d
        last.setdefault(d.year, d)
    out = {}
    for year, end in sorted(last.items()):
        g = station_glance(values, end, settings)
        if g:
            out[str(year)] = {**g, "end": end.isoformat()}
    return out


def region_glance(data_dir, region, settings):
    """{"asOf": {feature: last day with data}, "stations": {station id: {feature: station_glance}},
    "region": {feature: {"recent", "baseline", "diff", "n": stations that qualify, "partial": how many of them have partial data, "of": stations with data}}}.
    A feature, or a station's feature, with nothing to show is left out."""
    out = {"asOf": {}, "stations": defaultdict(dict), "region": {}}
    ids = {s.id for s in region.stations}
    for feature, stat in settings.glance_statistic.items():
        rows = daily.read_daily(daily.daily_path(data_dir, region.id, feature))
        gap = settings.screening_daily_max_gap.get(feature)
        excluded = daily.screen(rows, gap, settings.screening_min_years) if gap is not None else frozenset()
        by_station = defaultdict(dict)
        for r in rows:
            if r.station_id in ids and (r.station_id, r.date, stat) not in excluded:
                by_station[r.station_id][r.date] = getattr(r, stat)
        if not by_station:
            continue
        end = max(max(v) for v in by_station.values())
        out["asOf"][feature] = end.isoformat()
        found = {}
        for sid, values in by_station.items():
            g = station_glance(values, end, settings)
            if g:
                found[sid] = g
                out["stations"][sid][feature] = g
        if found:
            n = len(found)
            out["region"][feature] = {k: round(sum(g[k] for g in found.values()) / n, 2) for k in ("recent", "baseline", "diff")}
            out["region"][feature].update(n=n, partial=sum(g["coverage"] < settings.by_year_min_coverage for g in found.values()), of=len(by_station))
    out["stations"] = dict(out["stations"])
    return out
