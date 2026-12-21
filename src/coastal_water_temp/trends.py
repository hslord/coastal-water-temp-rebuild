"""Ranking plots: how much each station's water temperature and daily high tide change per decade.

For each station, one number per year (the average of that year's daily values: the daily mean or the
daily highest value, set per plot in settings, trends section), then a straight line through those yearly
numbers from settings.trends_start_year to the last complete year. The line's slope is the change per
decade, and its confidence range (settings.trends_confidence) decides the bar colour and is in the tooltip. A year counts
when the station has data on at least settings.by_year_min_coverage of its days, and a station is ranked
when at least settings.trends_min_year_share of the window's years count. The yearly numbers leave out the
days the chart screening leaves out (daily.screen), so the plots and charts agree.

The range treats the years as independent. Warm and cool years tend to come in runs, so the true
uncertainty is somewhat wider.
"""
import calendar
from collections import defaultdict
from statistics import NormalDist

from coastal_water_temp import daily


def t_critical(df, confidence):
    """The two-sided Student t value for `df` degrees of freedom (Cornish-Fisher expansion of the normal value)."""
    z = NormalDist().inv_cdf(0.5 + confidence / 2)
    return (z + (z**3 + z) / (4 * df) + (5 * z**5 + 16 * z**3 + 3 * z) / (96 * df**2)
            + (3 * z**7 + 19 * z**5 + 17 * z**3 - 15 * z) / (384 * df**3))


def yearly_averages(values, years, min_coverage):
    """{year: average} of the {date: daily value} values, for the years in `years` with data on at least
    min_coverage of their days."""
    by_year = defaultdict(list)
    for d, v in values.items():
        if d.year in years:
            by_year[d.year].append(v)
    return {y: sum(v) / len(v) for y, v in by_year.items()
            if len(v) >= min_coverage * (366 if calendar.isleap(y) else 365)}


def trend(points, confidence):
    """(slope per decade, half-width of its confidence range per decade) of the least-squares line through
    [(year, value)] points; needs at least three points."""
    n = len(points)
    mean_x = sum(x for x, _ in points) / n
    mean_y = sum(y for _, y in points) / n
    sxx = sum((x - mean_x) ** 2 for x, _ in points)
    slope = sum((x - mean_x) * (y - mean_y) for x, y in points) / sxx
    residual = sum((y - (mean_y + slope * (x - mean_x))) ** 2 for x, y in points)
    standard_error = (residual / (n - 2) / sxx) ** 0.5
    return slope * 10, t_critical(n - 2, confidence) * standard_error * 10


def last_complete_year(end):
    """The year of the latest day with data, or the year before when that year is not finished."""
    return end.year if (end.month, end.day) == (12, 31) else end.year - 1


def region_trends(data_dir, region, settings):
    """{"start", "end", "plots": [{"key", "title", "unit", "rows": [{"id", "name", "slope", "half", "years"}]}]}
    with each plot's stations sorted from the largest change down. A plot with no ranked stations has no rows."""
    names = {s.id: s.name for s in region.stations}
    out = {"start": settings.trends_start_year, "end": None, "decimals": settings.trends_decimals,
           "confidence": settings.trends_confidence, "labelChars": settings.trends_label_chars, "labelPad": settings.trends_label_pad, "minYearShare": settings.trends_min_year_share, "plots": []}
    for feature, plot in settings.trends.items():
        rows = daily.read_daily(daily.daily_path(data_dir, region.id, feature))
        gap = settings.screening_daily_max_gap.get(feature)
        excluded = daily.screen(rows, gap, settings.screening_min_years) if gap is not None else frozenset()
        by_station = defaultdict(dict)
        for r in rows:
            if r.station_id in names and (r.station_id, r.date, plot.statistic) not in excluded:
                by_station[r.station_id][r.date] = getattr(r, plot.statistic)
        ranked = []
        if by_station:
            end = last_complete_year(max(max(v) for v in by_station.values()))
            out["end"] = max(out["end"] or end, end)
            years = set(range(settings.trends_start_year, end + 1))
            for sid, values in by_station.items():
                yearly = yearly_averages(values, years, settings.by_year_min_coverage)
                if len(yearly) >= max(3, settings.trends_min_year_share * len(years)):
                    slope, half = trend(sorted(yearly.items()), settings.trends_confidence)
                    ranked.append({"id": sid, "name": names[sid], "slope": round(slope, 3), "half": round(half, 3), "years": len(yearly)})
        ranked.sort(key=lambda r: r["slope"], reverse=True)
        out["plots"].append({"key": feature, "title": plot.title, "unit": plot.unit, "rows": ranked})
    return out
