"""Build a region's static HTML pages. The CSV is built in the browser on click."""
import json
from datetime import date
from html import escape
from importlib import resources
from pathlib import Path
from string import Template
from zoneinfo import ZoneInfo

from coastal_water_temp import glance, trend_data, trends
from coastal_water_temp.means import aggregate

STATIC = ("site.css", "favicon.svg", "trend_logic.js", "chart_common.js", "trend_map.js", "station.js")


def _read(name):
    return resources.files("coastal_water_temp").joinpath(name).read_text(encoding="utf-8")


def _page(settings, region, title, content, active, path, updated="", head_extra="", scripts="", wide=False):
    """A page: the shared header, navigation and footer (templates/base.html, texts in settings, site section)
    around `content`. `active` is "map", "station" or "table", the navigation entry marked as the current page.
    `path` is the page's address on the site ("" for the home page); the page names it as its canonical address."""
    current = ' aria-current="page"'
    return Template(_read("templates/base.html")).substitute(
        canonical=escape(f"{settings.site_url}/{path}"), title=escape(f"{title} - {settings.site_name}"), description=escape(settings.site_description), fonts_url=escape(settings.site_fonts_url), head_extra=head_extra,
        site_name=escape(settings.site_name), nav_map=escape(settings.site_nav_map), nav_station=escape(settings.site_nav_station), nav_table=escape(settings.site_nav_table),
        map_href=escape(f"{region.id}-map.html"), station_href=escape(f"{region.id}-station.html"), table_href=escape(f"{region.id}.html"),
        map_current=current if active == "map" else "", station_current=current if active == "station" else "", table_current=current if active == "table" else "",
        main_class=" wide" if wide else "",
        content=content, footer=escape(settings.site_footer), source_url=escape(settings.site_source_url),
        updated=escape(updated), scripts=scripts)


def _write_static(out, names):
    (out / "assets").mkdir(parents=True, exist_ok=True)
    for name in names:
        (out / "assets" / name).write_text(_read(f"static/{name}"), encoding="utf-8")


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


def _cell(tag, text, href, label=None):
    """One table cell. `label` (the column heading) goes in a data-label attribute, which the stylesheet shows
    beside each value when a phone-width screen lays the rows out as cards."""
    body = escape(text)
    if href:
        body = f'<a href="{escape(href)}">{body}</a>'
    attr = f' data-label="{escape(label)}"' if label else ""
    return f"<{tag}{attr}>{body}</{tag}>"


def render_page(region, means_rows, end_year, recent, now, settings):
    title = settings.table_title.format(region=region.title)
    labels = columns(settings)
    head = "".join(_cell("th", c, None) for c in labels)
    body = "\n".join("<tr>" + "".join(_cell("td", t, h, label) for (t, h), label in zip(row, labels, strict=True)) + "</tr>"
                     for row in table_rows(region, means_rows, end_year, recent, now, settings))
    content = Template(_read("templates/page.html")).substitute(title=escape(title), head=head, body=body, region_id=escape(region.id))
    return _page(settings, region, title, content, "table", f"{region.id}.html", f"Updated {now.day} {now:%b %Y}")


def _features_json(settings):
    return [{"key": k, "title": f.title, "glanceTitle": f.glance_title, "glanceUnit": f.glance_unit, "upWord": f.up_word, "downWord": f.down_word}
            for k, f in settings.features.items()]


def render_map_page(region, settings, at_a_glance=None, ranking=None):
    """The map page: the region's at-a-glance cards, the map and station list, and the ranking plots; each station
    links to the station page.
    `at_a_glance` is what glance.region_glance returns (the recent year against the 10 years before).
    `ranking` is what trends.region_trends returns (the change per decade for the ranking plots)."""
    stations = [{"id": s.id, "name": s.name, "source": s.source, "lat": s.lat, "lon": s.lon} for s in region.stations]
    page = {"regionId": region.id, "stationPage": f"{region.id}-station.html", "byYearMinCoverage": settings.by_year_min_coverage,
            "glanceMinCoverage": settings.glance_min_coverage, "glanceDecimals": settings.glance_decimals,
            "glanceSameWord": settings.glance_same_word, "features": _features_json(settings),
            "chart": settings.chart, "trends": ranking or {"start": None, "end": None, "plots": []}, "stations": stations,
            "glance": at_a_glance or {"asOf": {}, "stations": {}, "region": {}}}
    days = sorted(date.fromisoformat(d) for d in page["glance"]["asOf"].values())
    through = f"{days[-1].day} {days[-1]:%b %Y}" if days else ""
    subline = "The last 12 months" + (f", to {through}," if through else "") + " against the 10 years before."
    content = Template(_read("templates/map.html")).substitute(heading=escape(settings.site_map_heading), subline=escape(subline),
                                                               site_name=escape(settings.site_name), lede=escape(settings.site_map_lede.format(region=region.title)),
                                                               table_href=escape(f"{region.id}.html"))
    scripts = Template(_read("templates/map_scripts.html")).substitute(page_json=json.dumps(page).replace("</", "<\\/"))
    path = "" if region.id == settings.home_region else f"{region.id}-map.html"  # the home region's map page is also the home page
    return _page(settings, region, f"Trend charts for {region.title}", content, "map", path, f"Data through {through}" if through else "",
                 _read("templates/map_head.html"), scripts)


def render_station_page(region, settings, available):
    """The station page: the four charts and their settings for one station, picked from a menu on the page.
    `available` is what trend_data.write_trend_data returns: for each station, its features with data and the
    years with hourly values for each."""
    none = {"features": [], "hourly": {}}
    stations = [{"id": s.id, "name": s.name, "source": s.source,
                 "url": settings.sources[s.source].station_page_url.format(id=s.id),
                 "features": available.get(s.id, none)["features"], "hourly": available.get(s.id, none)["hourly"],
                 "hourlyStats": available.get(s.id, none).get("hourlyStats", []), "since": available.get(s.id, none).get("since", "")} for s in region.stations]
    page = {"regionId": region.id, "timezone": region.timezone, "autoWeeks": settings.hourly_auto_weeks,
            "byYearMinCoverage": settings.by_year_min_coverage, "glanceDecimals": settings.glance_decimals,
            "glanceSameWord": settings.glance_same_word, "features": _features_json(settings), "chart": settings.chart, "stations": stations}
    content = _read("templates/station.html")
    scripts = Template(_read("templates/station_scripts.html")).substitute(page_json=json.dumps(page).replace("</", "<\\/"))
    return _page(settings, region, f"Station charts for {region.title}", content, "station", f"{region.id}-station.html", scripts=scripts, wide=True)


def write_map(site_dir, region, html, settings):
    """Write <region id>-map.html and the files it loads (assets/), and also index.html (the site's home page)
    when this is the home region in the settings."""
    out = Path(site_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{region.id}-map.html").write_text(html, encoding="utf-8")
    if region.id == settings.home_region:
        (out / "index.html").write_text(html, encoding="utf-8")
    _write_static(out, STATIC)


def write_station(site_dir, region, html):
    """Write <region id>-station.html and the files it loads (assets/)."""
    out = Path(site_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{region.id}-station.html").write_text(html, encoding="utf-8")
    _write_static(out, STATIC)


def write_site(site_dir, region, html):
    """Write <region id>.html (the monthly table) and the stylesheet and icon it loads."""
    out = Path(site_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{region.id}.html").write_text(html, encoding="utf-8")
    _write_static(out, ("site.css", "favicon.svg"))


def write_search_files(site_dir, settings):
    """Write sitemap.xml and robots.txt from the pages in the site folder, so every region built so far is listed.
    The home region's map page is the home page's address, so its own file is left out."""
    out = Path(site_dir)
    pages = sorted(p.name for p in out.glob("*.html"))
    skip = f"{settings.home_region}-map.html"
    urls = [f"{settings.site_url}/" if name == "index.html" else f"{settings.site_url}/{name}" for name in pages if name != skip]
    entries = "\n".join(f"  <url><loc>{escape(u)}</loc></url>" for u in urls)
    (out / "sitemap.xml").write_text(f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{entries}\n</urlset>\n', encoding="utf-8")
    (out / "robots.txt").write_text(f"User-agent: *\nAllow: /\n\nSitemap: {settings.site_url}/sitemap.xml\n", encoding="utf-8")


def build_map(site_dir, data_dir, region, settings):
    """Write the per-station chart data, the region's map page and station page, and the sitemap and robots files."""
    available = trend_data.write_trend_data(site_dir, data_dir, region, settings)
    write_map(site_dir, region, render_map_page(region, settings, glance.region_glance(data_dir, region, settings),
                                                trends.region_trends(data_dir, region, settings)), settings)
    write_station(site_dir, region, render_station_page(region, settings, available))
    write_search_files(site_dir, settings)
