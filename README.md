# coastal-water-temp-rebuild

A rebuild of the decommissioned NOAA NCEI Coastal Water Temperature Guide, published as **The Tempist**: a website for exploring coastal water temperature, air temperature, wind and high tide, built from NOAA NDBC and CO-OPS data.

The project currently covers one region, New England, with its 33 stations listed in `config/regions/northern-atlantic-coast.toml` (the file name and region id predate the title). A region is added with one config file in `config/regions/` that names its stations from NDBC or CO-OPS.

**Live site:** [thetempist.com](https://thetempist.com/)

## What the Site Shows
Three pages per region, linked from the header on every page:
- **Map** (the home page, `index.html`): an introduction, then *Trends at a Glance* (how the last 12 months compare with the 10 years before, for water temperature, air temperature, wind and daily high tide), a map and list of stations, and *Which stations are changing most?*, two ranking plots of the change per decade in water temperature and in daily high tide. Clicking a station, a map marker or a ranking bar opens that station's charts.
- **Station Charts** (`<region id>-station.html`): one page for every station, chosen from a menu in the title. Four charts (water temperature, air temperature, wind, daily high tide) show a year's daily mean with its daily low to high, or hourly values when zoomed in, against the normal, the typical range and the extremes for each day. Settings let you choose the year, a second year to compare, the time span, daily or hourly values, a "difference from normal" view, a by-year view with a trend line, and the years that define normal. One chart shows large and clicking a smaller one swaps it in. A link can carry the station and settings after the `#`. The header shows the station's source and the month its data begins.
- **Water Temp Table** (`<region id>.html`): the original guide's table, with each station's recent temperature and its monthly averages, and a CSV download.

## Data Refresh Rules
- A daily GitHub Action (10:17 UTC) refreshes each station's recent temperature, the current year's daily means (`data/daily/`) and hourly values (`data/hourly/`), rebuilds the pages and publishes them to GitHub Pages.
- A monthly GitHub Action (the 2nd, 09:43 UTC) adds a year to the monthly averages when that year is complete, fetches any missing completed years of hourly values, recalculates the hourly normal, typical range and extremes (`data/hourly_stats/`), rebuilds the pages and publishes them.
- The live site changes only when one of these runs (or when you start one from the Actions tab with *Run workflow*). The data used to build the pages is stored in `data/`.
- A CI workflow runs the tests and the linter on every pull request and push to `main`.

## Calculation Rules
Values are in °F (water and air temperature), knots (wind) and feet above MLLW (observed water level). All thresholds below are in `config/settings.toml`.
- **Monthly averages (table):** each JAN-DEC value is the mean water temperature for that station and month across all completed years, weighted by the number of hourly readings. A year is included only when both NDBC and CO-OPS have data for it, so the averages end at the latest year that both sources have. The files in `data/means/` show which years are included.
- **Outlier screening (table):** a station-month is excluded from the averages if its mean is 15 °F or more from that station's median for that calendar month. Screening applies to stations with at least 8 years of that month and to the monthly averages only. The stored rows in `data/means/` keep all values.
- **Recent temperature:** the latest reading is shown if it is under 48 hours old. Otherwise the cell is blank. Times are shown in the region's local time zone.
- **Chart screening:** when the chart data is built, a daily value is left out if it is too far from the station's median for that calendar day (15 °F water temperature, 40 °F air temperature, 45 knots wind, 6 feet water level), and an hourly value is left out if it differs from the average of the hour before and after by at least a set amount (5 °F water temperature, 12 °F air temperature, 20 knots wind, 4 feet water level). Stored files are never changed. The same screening feeds the ranking plots and the at-a-glance numbers, so they agree with the charts.
- **Normal, typical range and extremes:** for each day (or hour), the normal is the average across the chosen years, the typical range is the middle half of those years (25th to 75th percentile) and the extremes are the lowest and highest values. A day needs at least 3 years of data to have a typical range, and the by-year trend line needs at least 8 years.
- **Trends at a Glance:** the average of the daily values over the last 365 days against the average over the 3,650 days before that. The daily value is the day's mean, except high tide, which is the day's highest hourly observed water level (so it includes storm surge). A station gets numbers only with data on at least 70% of the days in both periods, and they are labeled "partial data" under 80%. Region numbers average the stations that count.
- **Ranking plots:** for each station, a straight line through its yearly averages from 2000 to the last complete year gives the change per decade. A year counts with data on at least 80% of its days, and a station is ranked when 80% of the years count. A bar is blue when the 95% range for the trend is entirely above or below zero and gray when it includes zero. The range treats years as independent, so the true uncertainty is somewhat wider. Tide trends need a record longer than the 18.6-year tidal cycle to be reliable.
- **Start years:** stations began recording in different years, so their averages and charts cover different periods. Compare stations with that in mind. The CO-OPS download starts in 1990, so a tide station's "data since" month can be January 1990 even if the station's record is older.

## Data Sources and Limitations
- Buoy data comes from NOAA's National Data Buoy Center (NDBC). Tide station data comes from NOAA's Center for Operational Oceanographic Products and Services (CO-OPS). Station names are copied from those sources. Requests run one at a time with a pause between them, and the jobs stop on HTTP 403 or 429.
- Tide stations measure water level and sometimes water temperature, air temperature and wind. Buoys do not measure water level. A feature a station does not measure shows as "not measured" on its charts and is left out of the rankings.
- A station with no recent reading remains in the table, with a blank recent temperature and its monthly averages. The coverage report below gives each station's last valid reading.
- Several New England stations are new or short records (for example the Gulf of Maine buoys, whose archive starts in 2025). They appear on the map and charts but are not ranked until they have enough years.
- Early CO-OPS water temperature data contains impossible values that have normal quality flags. The screening above excludes them.
- NDBC has no yearly file for the current year, and its realtime file covers only the last 45 days. A buoy's current-year data before that window stays empty until the year's yearly file is published, so current-year charts and at-a-glance numbers can be thin for NDBC stations.
- The site is a data display, not a navigation or safety tool.

## Station Coverage Report
[`reports/coverage_table.md`](reports/coverage_table.md) (also available as [CSV](reports/coverage_table.csv)) is a one-time snapshot of water temperature coverage, with one row per station, for the 22 stations the project began with (November 2026). Stations added since then are not in it.
- **Realtime check:** PASS if the station reported a valid reading in the 365 days before the run. FAIL stations show their last valid reading.
- **Coverage %:** valid readings divided by the readings expected in the window. "Hourly" is the CO-OPS hourly value. For NDBC, it is any clock hour with at least one valid reading.
- **Windows:** the run year so far (NDBC: the last 45 days), the full history before that year, and the last 5, 10, 20 and 30 years before it. A last-N-years cell is blank when the station's record starts after the window begins.
- **Limitation:** the percentages count any reported value, including the impossible early CO-OPS readings that the screening excludes. They measure how often a station reported a value.

The scripts that produced the table are in `reports/scripts/`. They are one-off scripts, separate from the data pipeline.

## Running Locally
```
make install
make test
make lint
uv run cwt-recent config/regions/northern-atlantic-coast.toml
uv run cwt-monthly config/regions/northern-atlantic-coast.toml
```
The pages are written to `site/`. To view them, serve that folder, for example `cd site && python3 -m http.server 8000`, and open `http://localhost:8000/`. The first monthly run for a region fetches all history and takes about 20 to 25 minutes (a few new stations take less). Raw responses are cached in `cache/`, so an interrupted run resumes where it stopped. The daily job is quick.

## Project Structure
- `config/regions/`: one TOML file per region, with the region `id`, `title` and `timezone`, and its stations (`id`, `source`, `name`, `lat`, `lon`).
- `config/settings.toml`: everything the pages and calculations use that is not a fixed fact about a source: the site name, navigation labels, introduction, footer and address; the screening thresholds; the history start years; the at-a-glance and ranking rules; the chart colours, fonts and defaults; the table's title and columns; the home region; and each source's address and request pause. Page values are kept here rather than in the Python or JavaScript.
- `src/coastal_water_temp/adapters/`: one module per data source (`ndbc.py`, `coops.py`), each with the same two functions.
- Data and calculations: `means.py` (monthly means and screening), `daily.py`, `hourly.py` and `hourly_stats.py` (daily means, hourly values, and the hourly normal and ranges), `recent_readings.py` (latest readings), `glance.py` (Trends at a Glance), `trends.py` (ranking plots) and `trend_data.py` (the per-station chart data and screening).
- `src/coastal_water_temp/render.py`: builds every page from `templates/` (`base.html` for the header and footer, plus the table, map and station templates) and writes `sitemap.xml` and `robots.txt`.
- `src/coastal_water_temp/static/`: the stylesheet, the favicon and the page scripts: `trend_map.js` (map page), `station.js` (station page), `chart_common.js` and `trend_logic.js` (shared chart code). Plotly and Leaflet load from CDNs.
- `src/coastal_water_temp/jobs/`: the daily (`recent`) and monthly jobs, run with `cwt-recent` and `cwt-monthly`.
- `data/`: the stored data the pages are built from: `means/`, `daily/`, `hourly/`, `hourly_stats/` and `recent/`.
- `.github/workflows/`: the two scheduled Actions and the CI check.

To add a region, add one TOML file in `config/regions/`. To add stations to a region, add them to its file and run the monthly job to fetch their history. Each region's table page is published as `<region id>.html`, its map as `<region id>-map.html` (the home region's map is `index.html`) and its station charts as `<region id>-station.html`.

## Data Credit
Water temperature, air temperature, wind and water level data come from NOAA NDBC and NOAA CO-OPS. This project is not affiliated with or endorsed by NOAA.
