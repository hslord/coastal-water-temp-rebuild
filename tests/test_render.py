import json
import re
from datetime import UTC, datetime
from html.parser import HTMLParser

from helpers import SETTINGS

from coastal_water_temp.means import MeanRow
from coastal_water_temp.regions import Region, Station
from coastal_water_temp.render import (
    columns,
    render_map_page,
    render_page,
    table_rows,
    write_map,
)

REGION = Region("test-coast", "Test Coast", "America/New_York", (
    Station("44007", "ndbc", "BUOY & Co", 43.5, -70.1),
    Station("8447930", "coops", "Woods Hole", 41.5, -70.7),
    Station("8454049", "coops", "Quonset Point", 41.6, -71.4),
))
MEANS = [MeanRow("44007", 2020, 1, 2, 15.0), MeanRow("44007", 2021, 1, 1, 30.0), MeanRow("8447930", 2020, 7, 1, 70.04)]
NOW = datetime(2026, 1, 15, 18, 0, tzinfo=UTC)


class Cells(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows, self.links, self.caption, self._in = [], [], "", None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.rows.append([])
        if tag in ("td", "th", "caption"):
            self._in = tag
            if tag != "caption":
                self.rows[-1].append("")
        if tag == "a" and self._in == "td":  # table cells only, not the footer
            self.links.append(dict(attrs)["href"])

    def handle_endtag(self, tag):
        if tag in ("td", "th", "caption"):
            self._in = None

    def handle_data(self, data):
        if self._in == "caption":
            self.caption += data
        elif self._in:
            self.rows[-1][-1] += data


def page(recent, now=NOW):
    p = Cells()
    p.feed(render_page(REGION, MEANS, 2021, recent, now, SETTINGS))
    return p


def test_title_columns_and_one_row_per_station_in_config_order():
    p = page({})
    assert p.caption == "Monthly average water temperature (°F), Test Coast"
    assert p.rows[0] == list(columns(SETTINGS))
    assert [r[0] for r in p.rows[1:]] == ["44007", "8447930", "8454049"]


def test_station_names_link_to_station_pages_and_temperatures_are_plain_text():
    recent = {"44007": (datetime(2026, 1, 15, 17, 18, tzinfo=UTC), 41.234), "8447930": (datetime(2026, 1, 15, 17, 0, tzinfo=UTC), 40.0)}
    p = page(recent)
    assert p.links == ["https://www.ndbc.noaa.gov/station_page.php?station=44007",
                       "https://tidesandcurrents.noaa.gov/physocean.html?id=8447930",
                       "https://tidesandcurrents.noaa.gov/physocean.html?id=8454049"]
    assert p.rows[1][1] == "BUOY & Co"
    assert p.rows[1][2:4] == ["41.2", "2026-01-15 12:18 EST"]


def test_no_reading_or_reading_older_than_48_hours_is_blank_and_keeps_means():
    old = datetime(2026, 1, 13, 17, 59, tzinfo=UTC)
    p = page({"44007": (old, 41.0)})
    assert p.rows[1][2:4] == ["", ""] and p.rows[3][2:4] == ["", ""]
    assert len(p.links) == 3  # names still link when there is no recent reading
    assert p.rows[1][4] == "20.0"  # January weighted mean, still shown


def test_reading_exactly_48_hours_old_is_shown():
    t = datetime(2026, 1, 13, 18, 0, tzinfo=UTC)
    assert page({"44007": (t, 41.0)}).rows[1][2] == "41.0"


def test_time_uses_edt_in_summer():
    now = datetime(2026, 7, 15, 18, 0, tzinfo=UTC)
    t = datetime(2026, 7, 15, 17, 18, tzinfo=UTC)
    assert page({"44007": (t, 60.0)}, now).rows[1][3] == "2026-07-15 13:18 EDT"


def test_monthly_values_and_blank_months():
    rows = table_rows(REGION, MEANS, 2021, {}, NOW, SETTINGS)
    assert [c[0] for c in rows[0][4:]] == ["20.0"] + [""] * 11
    assert rows[1][4 + 6][0] == "70.0"
    assert all(c[0] == "" for c in rows[2][4:])


def test_page_has_csv_download_button():
    html = render_page(REGION, MEANS, 2021, {}, NOW, SETTINGS)
    assert "downloadCsv()" in html and "test-coast.csv" in html


def test_home_region_map_page_is_also_written_as_index(tmp_path):
    from dataclasses import replace

    html = render_map_page(REGION, SETTINGS, {})
    write_map(tmp_path / "a", REGION, html, replace(SETTINGS, home_region="test-coast"))
    assert (tmp_path / "a" / "index.html").read_text() == html == (tmp_path / "a" / "test-coast-map.html").read_text()
    write_map(tmp_path / "b", REGION, html, replace(SETTINGS, home_region="other"))
    assert not (tmp_path / "b" / "index.html").exists() and (tmp_path / "b" / "test-coast-map.html").exists()


def test_the_table_page_is_not_the_home_page(tmp_path):
    from coastal_water_temp.render import write_site

    write_site(tmp_path, REGION, render_page(REGION, MEANS, 2021, {}, NOW, SETTINGS))
    assert (tmp_path / "test-coast.html").exists() and not (tmp_path / "index.html").exists()


def test_table_page_links_to_the_map_page():
    html = render_page(REGION, MEANS, 2021, {}, NOW, SETTINGS)
    assert 'href="test-coast-map.html"' in html


def test_map_page_lists_every_station_with_coordinates_features_and_station_page_links():
    html = render_map_page(REGION, SETTINGS, {"8447930": {"features": ["water_temp", "wind"], "hourly": {"wind": [2025, 2026]}, "hourlyStats": ["wind"]}})
    page = json.loads(re.search(r"window.MAP_PAGE = (.*?);</script>", html, re.DOTALL).group(1))
    assert page["regionId"] == "test-coast" and page["timezone"] == "America/New_York"
    assert [s["id"] for s in page["stations"]] == ["44007", "8447930", "8454049"]
    wh = page["stations"][1]
    assert (wh["lat"], wh["lon"], wh["features"]) == (41.5, -70.7, ["water_temp", "wind"])
    assert wh["hourly"] == {"wind": [2025, 2026]} and wh["hourlyStats"] == ["wind"] and page["autoWeeks"] == SETTINGS.hourly_auto_weeks and page["byYearMinCoverage"] == 0.8
    assert page["stations"][0]["hourlyStats"] == []
    assert wh["url"] == SETTINGS.sources["coops"].station_page_url.format(id="8447930")
    assert page["stations"][0]["features"] == []  # no data files for this station
    assert [f["key"] for f in page["features"]] == ["water_temp", "air_temp", "wind", "water_level"] and page["glanceDecimals"] == 2
    assert page["trends"]["plots"] == [] and 'id="trend-plots"' in html  # no ranking passed: an empty list
    assert page["chart"]["year_a"] == SETTINGS.chart["year_a"] and page["chart"]["span_days"]["year"] == 365
    assert 'href="test-coast.html"' in html  # link back to the table


def test_map_page_data_cannot_close_the_script_tag():
    region = Region("r", "R", "UTC", (Station("1", "ndbc", "</script><b>x", 1.0, 1.0),))
    html = render_map_page(region, SETTINGS, {})
    assert "</script><b>" not in html


def test_write_map_writes_the_page_and_its_scripts(tmp_path):
    write_map(tmp_path, REGION, render_map_page(REGION, SETTINGS, {}), SETTINGS)
    assert (tmp_path / "test-coast-map.html").exists()
    for name in ("trend_logic.js", "trend_map.js"):
        assert (tmp_path / "assets" / name).stat().st_size > 1000


def test_both_pages_share_the_header_navigation_and_footer_from_settings():
    table = render_page(REGION, MEANS, 2021, {}, NOW, SETTINGS)
    map_page = render_map_page(REGION, SETTINGS, {})
    for html in (table, map_page):
        assert f'class="wordmark" href="index.html">{SETTINGS.site_name}<' in html
        assert 'href="test-coast-map.html"' in html and 'href="test-coast.html"' in html
        assert SETTINGS.site_footer in html and SETTINGS.site_source_url in html and 'href="assets/site.css"' in html
    assert f'href="test-coast.html" aria-current="page">{SETTINGS.site_nav_table}' in table
    assert f'href="test-coast-map.html" aria-current="page">{SETTINGS.site_nav_map}' in map_page
    assert "Updated 15 Jan 2026" in table


def test_map_page_heading_and_data_date_come_from_the_glance_dates():
    glance = {"asOf": {"water_temp": "2026-12-20", "wind": "2026-12-18"}, "stations": {}, "region": {}}
    html = render_map_page(REGION, SETTINGS, {}, glance)
    assert SETTINGS.site_map_heading in html and "Data through 20 Dec 2026" in html and "to 20 Dec 2026," in html


def test_the_stylesheet_is_written_with_each_page(tmp_path):
    from coastal_water_temp.render import write_site

    write_site(tmp_path / "a", REGION, "<html></html>")
    assert (tmp_path / "a" / "assets" / "site.css").stat().st_size > 1000
    write_map(tmp_path / "b", REGION, "<html></html>", SETTINGS)
    assert (tmp_path / "b" / "assets" / "site.css").exists() and (tmp_path / "b" / "assets" / "favicon.svg").exists()


def test_pages_carry_a_description_icon_and_link_preview_tags():
    for html in (render_page(REGION, MEANS, 2021, {}, NOW, SETTINGS), render_map_page(REGION, SETTINGS, {})):
        assert f'<meta name="description" content="{SETTINGS.site_description}">' in html
        assert 'rel="icon" href="assets/favicon.svg"' in html and 'property="og:title"' in html


def test_map_page_notes_are_collapsed():
    assert render_map_page(REGION, SETTINGS, {}).count('<details class="how">') == 2


def test_station_pop_up_has_a_title_row_with_the_noaa_link_and_close():
    html = render_map_page(REGION, SETTINGS, {})
    head = html[html.index('class="dlg-head"'):html.index('class="bar"')]
    assert 'id="dlg-name"' in head and 'id="station-link"' in head and 'id="close"' in head
    assert 'id="station-link"' not in html[html.index('class="bar"'):]


def test_pop_up_keeps_station_and_year_up_front_and_the_rest_under_advanced_with_chart_tabs():
    html = render_map_page(REGION, SETTINGS, {})
    bar = html[html.index('class="bar"'):html.index('id="glance-station"')]
    front, advanced = bar[:bar.index('id="advanced"')], bar[bar.index('id="advanced"'):]
    assert 'id="station-select"' in front and 'id="year"' in front and 'id="advanced-toggle"' in front
    for control in ("view", "compare-year", "from-year", "span", "show", "resolution", "reset"):
        assert f'id="{control}"' in advanced and f'id="{control}"' not in front
    assert 'id="chart-tabs"' in html


def test_table_cells_carry_their_column_heading_for_the_phone_layout():
    html = render_page(REGION, MEANS, 2021, {}, NOW, SETTINGS)
    first_row = html[html.index("<tbody>"):html.index("</tr>", html.index("<tbody>"))]
    labels = re.findall(r'<td data-label="([^"]*)"', first_row)
    assert labels == list(columns(SETTINGS)) and "JAN" in labels
