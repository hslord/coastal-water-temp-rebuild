# coastal-water-temp-rebuild

The source for **The Tempist** ([thetempist.com](https://thetempist.com/)), a website for exploring coastal water temperature, air temperature, wind and high tide. It began as a rebuild of NOAA's decommissioned Coastal Water Temperature Guide. A Python program builds the site as static pages from NOAA data, and GitHub Actions refresh and publish it on a schedule.

The site currently covers one region, New England: 33 stations, 18 from NOAA's National Data Buoy Center (NDBC: buoys and coastal stations) and 15 tide stations from NOAA's Center for Operational Oceanographic Products and Services (CO-OPS). They are listed in `config/regions/northern-atlantic-coast.toml` (the file name and region id predate the title "New England").

## What the Site Shows
Three pages per region, linked from the header:
- **Map** (the home page): an introduction, then *Trends at a Glance*, a map and list of stations, and *Which stations are changing most?*. Trends at a Glance compares the last 12 months with the 10 years before for water temperature, air temperature, wind and daily high tide, for the whole region. The ranking plots show each station's change per decade in water temperature and in daily high tide. A station in the list, a map marker or a ranking bar opens that station's charts.
- **Station Charts**: one page per region, with the station chosen from a menu in its title. Four charts (water temperature, air temperature, wind, daily high tide) show a year's daily mean with its daily low-to-high band, or hourly values when zoomed in, against the normal, the typical range and the extremes for each day. Settings choose the year, a second year to compare, a time span (3 days to a full year) and start date, daily or hourly values, "difference from normal", a by-year view with a trend line, and the years that define normal. Clicking a smaller chart makes it the large one. A link can carry the station and settings after the `#`. The header shows the station's source and the month its data begins.
- **Water Temp Table**: each station's recent water temperature, its observation time and its monthly averages (JAN to DEC), with a CSV download.

## How It Works
- **Sources:** NDBC realtime and yearly files, and the CO-OPS data API. Requests run one at a time with a pause between them, failed requests are retried, and the jobs stop on HTTP 403 or 429. Names, addresses and pauses are in `config/settings.toml`.
- **Daily job (`cwt-recent`):** updates each station's latest reading, the current year's daily means and hourly values, rebuilds the pages and writes `sitemap.xml` and `robots.txt`. A failed fetch keeps what is stored.
- **Monthly job (`cwt-monthly`):** adds a completed year to the monthly and daily means, fetches missing years of hourly values, recalculates the hourly normal, typical range and extremes, and rebuilds the pages.
- **GitHub Actions:** the daily job runs every day at 10:17 UTC, the monthly job on the 2nd at 09:43 UTC, and both can be started from the Actions tab with *Run workflow*. Each one commits the updated `data/` folder and deploys `site/` to GitHub Pages, so **the live site changes only when a workflow runs**. A CI workflow runs the tests and the linter on pull requests and on pushes to `main`.
- **Stored data (`data/`):** `means/` (monthly means), `daily/` (daily mean, low and high), `hourly/` (one file per station, feature and year), `hourly_stats/` (the hourly normal and ranges) and `recent/` (latest readings). Each feature is water temperature (°F), air temperature (°F), wind speed (knots) or observed water level (feet, MLLW).
- **Pages:** `render.py` fills the templates in `src/coastal_water_temp/templates/` with the stored data and `config/settings.toml`. The site address is `site.url` in the settings; the custom domain itself is set up outside this repository.

## Calculation Rules
All thresholds are in `config/settings.toml`.
- **Monthly averages (table):** each JAN to DEC value is the mean water temperature for that station and month across all completed years, weighted by the number of hourly readings. A year is included only when both NDBC and CO-OPS have data for it, so the averages end at the latest year that both sources have. `data/means/` shows which years are included. Air temperature, wind and water level means are stored there too but are not shown in the table.
- **Outlier screening (table):** a station-month is excluded from the averages if its mean is 15 °F or more from that station's median for that calendar month. Screening applies to stations with at least 8 years of that month. The stored rows keep all values.
- **Recent temperature:** the latest reading is shown if it is under 48 hours old, otherwise the cell is blank. Times are shown in the region's local time zone.
- **Chart screening:** when the chart data is built, a daily value is left out if it is too far from the station's median for that calendar day (water temperature 15 °F, air temperature 40 °F, wind 45 knots, water level 6 feet; stations with at least 8 years of that day). An hourly value is left out if it differs from the average of the hours before and after by at least 5 °F (water temperature), 12 °F (air temperature), 20 knots (wind) or 4 feet (water level). Stored files are not changed. The ranking plots and Trends at a Glance use the same screening, so they agree with the charts.
- **Normal, typical range and extremes:** for each day (or hour), the normal is the average across the chosen years, the typical range is the 25th to 75th percentile of those years and the extremes are the lowest and highest values. A day needs at least 3 years to have a typical range, and the by-year trend line needs at least 8 years. A year counts toward the normal and the trend only with data on at least 80% of the visible days.
- **Trends at a Glance:** the average of the daily values over the last 365 days against the average over the 3,650 days before. The daily value is the day's mean, except high tide, which is the day's highest hourly observed water level (so it includes storm surge). A station gets numbers only with data on at least 70% of the days in both periods, and they are marked "partial data" under 80%. Region numbers average the stations that count.
- **Ranking plots:** for each station, a straight line through its yearly averages from 2000 to the last complete year gives the change per decade. A year counts with data on at least 80% of its days, and a station is ranked when 80% of the years count. A bar is blue when the 95% range for the trend is entirely above or below zero and gray when it includes zero. The range treats years as independent, so the true uncertainty is somewhat wider. Tide trends need a record longer than the 18.6-year tidal cycle to be reliable.

## Limitations
- **Different start years:** stations began recording in different years, so their averages and charts cover different periods. The history download starts at 1970 for NDBC and 1990 for CO-OPS, so a tide station's "data since" month can be January 1990 even if its record is older.
- **Short records:** newer stations, such as the Gulf of Maine buoys (archive from 2025), appear on the map and charts but are not ranked until they have enough years.
- **Not every station measures every feature.** Buoys do not measure water level, and some tide stations lack water temperature, air temperature or wind. A feature a station does not measure shows as "not measured" on its charts and is left out of the rankings.
- **No recent reading:** a station with no recent reading stays in the table with a blank recent temperature and its monthly averages.
- **NDBC current-year data:** NDBC publishes a yearly file only after the year ends, and its realtime file covers only the last 45 days. For a station added mid-year, earlier current-year data is missing until the yearly file is published.
- **Early CO-OPS water temperature** contains impossible values with normal quality flags. The screening above excludes them.
- **Not for navigation or safety decisions.**

## Station Coverage Report
[`reports/coverage_table.md`](reports/coverage_table.md) (also [CSV](reports/coverage_table.csv)) is a one-time snapshot of water temperature coverage for the 22 stations the project began with (November 2026). It does not include the stations added since.
- **Realtime check:** PASS if the station reported a valid reading in the 365 days before the run. FAIL stations show their last valid reading.
- **Coverage %:** valid readings divided by the readings expected in the window. "Hourly" is the CO-OPS hourly value. For NDBC, it is any clock hour with at least one valid reading.
- **Windows:** the run year so far (NDBC: the last 45 days), the full history before that year, and the last 5, 10, 20 and 30 years before it. A last-N-years cell is blank when the station's record starts after the window begins.
- **Limitation:** the percentages count any reported value, including the impossible early CO-OPS readings that the screening excludes.

The scripts that produced the table are in `reports/scripts/`. They are one-off scripts, separate from the data pipeline.

## Running Locally
You need Python 3.11 or later and [uv](https://docs.astral.sh/uv/).
```
make install
make test
make lint
uv run cwt-recent config/regions/northern-atlantic-coast.toml
uv run cwt-monthly config/regions/northern-atlantic-coast.toml
```
The pages are written to `site/` (not committed). To view them, serve that folder, for example `cd site && python3 -m http.server 8000`, and open `http://localhost:8000/`. The first monthly run for a region fetches all its history and takes about 20 to 25 minutes. Raw responses are cached in `cache/` (not committed), so an interrupted run resumes where it stopped. The daily job is quick. The JavaScript logic tests run only on macOS and are skipped elsewhere.

## Adding Stations and Regions
- **A station:** add a `[[stations]]` entry (`id`, `source` of `ndbc` or `coops`, `name`, `lat`, `lon`) to the region's file in `config/regions/`, then run the monthly job to fetch its history and the daily job for its current readings.
- **A region:** add one TOML file in `config/regions/` with the region `id`, `title`, `timezone` and stations. Adding a region takes only config, no code. Its pages are published as `<region id>.html` (table), `<region id>-map.html` (map; the home region's map is the home page) and `<region id>-station.html` (station charts).

## Project Structure
- `config/regions/`: one TOML file per region.
- `config/settings.toml`: everything the pages and calculations use that is not a fixed fact about a source: site name, navigation labels, introduction and footer; screening thresholds; start years; Trends at a Glance and ranking rules; chart colours and defaults; the table's heading and columns; the home region; and each source's address and request pause. Page values live here rather than in the Python or JavaScript.
- `src/coastal_water_temp/adapters/`: one module per data source (`ndbc.py`, `coops.py`), plus the retry and error handling they share.
- `src/coastal_water_temp/`: `means.py`, `daily.py`, `hourly.py`, `hourly_stats.py` and `recent_readings.py` (stored data and its statistics), `glance.py` and `trends.py` (Trends at a Glance and the ranking plots), `trend_data.py` (the per-station chart data and chart screening), `regions.py` and `settings.py` (config loading), and `render.py` (builds every page, `sitemap.xml` and `robots.txt`).
- `src/coastal_water_temp/jobs/`: the daily (`recent`) and monthly jobs.
- `src/coastal_water_temp/templates/` and `static/`: page templates, the stylesheet, the favicon and the page scripts (`trend_map.js` for the map page, `station.js` for the station page, `chart_common.js` and `trend_logic.js` shared). Plotly and Leaflet load from CDNs.
- `data/`: the stored data (see How It Works).
- `tests/`: unit tests and small fixtures from real NDBC and CO-OPS responses.
- `reports/`: the coverage snapshot and its scripts.
- `.github/workflows/`: the two scheduled Actions and the CI check.

## Data Credit and License
Water temperature, air temperature, wind and water level data come from NOAA NDBC and NOAA CO-OPS. This project is not affiliated with or endorsed by NOAA. The code is released under the MIT License (see `LICENSE`).
