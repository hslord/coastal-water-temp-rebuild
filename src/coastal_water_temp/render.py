"""Build a region's static HTML page. The CSV is built in the browser on click."""
import json
from html import escape
from importlib import resources
from pathlib import Path
from string import Template
from zoneinfo import ZoneInfo

from coastal_water_temp import glance, trend_data, trends
from coastal_water_temp.means import aggregate


def columns(settings):
    """The table's column headings: the fixed ones, then the months (both in settings, table section)."""
    return (*settings.table_columns, *settings.table_months)



def table_rows(region, means_rows, end_year, recent, now, settings):
    """One row per configured station, in config order: a list of (text, href or None) cells.

    `recent` maps station id to (observation_time_utc, temp_f) or None. A reading older than
    the recent window in settings is shown as blank cells, like no reading.
    """
    monthly = aggregate(means_rows, end_year, settings.screening_max_gap_f, settings.screening_min_years)
    tz = ZoneInfo(region.timezone)
    rows = []
    for s in region.stations:
        cells = [(s.id, None), (s.name, settings.sources[s.source].station_page_url.format(id=s.id))]
        r = recent.get(s.id)
        if r and now - r[0] <= settings.recent_window:
            cells += [(f"{r[1]:.1f}", None), (r[0].astimezone(tz).strftime("%Y-%m-%d %H:%M %Z"), None)]
        else:
            cells += [("", None), ("", None)]
        by_month = monthly.get(s.id, {})
        cells += [(f"{by_month[m]:.1f}" if m in by_month else "", None) for m in range(1, 13)]
        rows.append(cells)
    return rows


def _cell(tag, text, href):
    body = escape(text)
    if href:
        body = f'<a href="{escape(href)}">{body}</a>'
    return f"<{tag}>{body}</{tag}>"


def render_page(region, means_rows, end_year, recent, now, settings):
    title = f"Monthly Average Temperature (°F) for {region.title}"
    head = "".join(_cell("th", c, None) for c in columns(settings))
    body = "\n".join("<tr>" + "".join(_cell("td", t, h) for t, h in row) + "</tr>"
                     for row in table_rows(region, means_rows, end_year, recent, now, settings))
    template = resources.files("coastal_water_temp").joinpath("templates/page.html").read_text(encoding="utf-8")
    return Template(template).substitute(title=escape(title), head=head, body=body, region_id=escape(region.id),
                                         map_href=escape(f"{region.id}-map.html"))


def render_map_page(region, settings, available, at_a_glance=None, ranking=None):
    """The map page. `available` is what trend_data.write_trend_data returns: for each station, its
    features with data and the years with hourly values for each.
    `at_a_glance` is what glance.region_glance returns (the recent year against the 10 years before).
    `ranking` is what trends.region_trends returns (the change per decade for the ranking plots)."""
    none = {"features": [], "hourly": {}}
    stations = [{"id": s.id, "name": s.name, "source": s.source, "lat": s.lat, "lon": s.lon,
                 "url": settings.sources[s.source].station_page_url.format(id=s.id),
                 "features": available.get(s.id, none)["features"], "hourly": available.get(s.id, none)["hourly"], "hourlyStats": available.get(s.id, none).get("hourlyStats", [])}
                for s in region.stations]
    page = {"regionId": region.id, "timezone": region.timezone, "autoWeeks": settings.hourly_auto_weeks, "byYearMinCoverage": settings.by_year_min_coverage, "glanceMinCoverage": settings.glance_min_coverage, "glanceDecimals": settings.glance_decimals,
            "features": [{"key": k, "title": f.title, "glanceTitle": f.glance_title, "glanceUnit": f.glance_unit} for k, f in settings.features.items()],
            "chart": settings.chart, "trends": ranking or {"start": None, "end": None, "plots": []}, "stations": stations,
            "glance": at_a_glance or {"asOf": {}, "stations": {}, "region": {}}}
    template = resources.files("coastal_water_temp").joinpath("templates/map.html").read_text(encoding="utf-8")
    return Template(template).substitute(title=escape(f"Trend charts for {region.title}"), table_href=escape(f"{region.id}.html"),
                                         page_json=json.dumps(page).replace("</", "<\\/"))


def write_map(site_dir, region, html):
    """Write <region id>-map.html and the scripts it loads (assets/)."""
    out = Path(site_dir)
    (out / "assets").mkdir(parents=True, exist_ok=True)
    (out / f"{region.id}-map.html").write_text(html, encoding="utf-8")
    for name in ("trend_logic.js", "trend_map.js"):
        (out / "assets" / name).write_text(resources.files("coastal_water_temp").joinpath(f"static/{name}").read_text(encoding="utf-8"), encoding="utf-8")


def write_site(site_dir, region, html, settings):
    """Write <region id>.html, and also index.html when this is the home region in the settings."""
    out = Path(site_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{region.id}.html").write_text(html, encoding="utf-8")
    if region.id == settings.home_region:
        (out / "index.html").write_text(html, encoding="utf-8")


def build_map(site_dir, data_dir, region, settings):
    """Write the per-station chart data and the region's map page."""
    available = trend_data.write_trend_data(site_dir, data_dir, region, settings)
    write_map(site_dir, region, render_map_page(region, settings, available, glance.region_glance(data_dir, region, settings),
                                                  trends.region_trends(data_dir, region, settings)))
