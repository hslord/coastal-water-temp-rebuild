from datetime import timedelta

import pytest
from helpers import ROOT, SETTINGS

from coastal_water_temp.settings import default_path, load_settings

MINIMAL = """
[screening]
max_gap_f = 10
min_years = 5
[screening.daily_max_gap]
a = 3
[screening.hourly_spike_gap]
a = 2
[display]
recent_window_hours = 12
[history]
active_window_days = 30
first_year = { a = 1990 }
[daily]
overlap_days = 3
water_level_recheck_days = 30
[hourly]
stats_pool_days = 3
stats_min_values = 30
auto_weeks = 4
[byyear]
min_coverage = 0.8
[glance]
recent_days = 365
baseline_days = 3650
min_coverage = 0.7
decimals = 2
same_word = "same"
summary_features = ["f"]
[glance.statistic]
f = "mean"
[features.f]
title = "F"
unit = "u"
glance_title = "F card"
glance_unit = " u"
up_word = "up"
down_word = "down"
summary_subject = "Thing"
[chart]
year_a = "#000000"
[chart.span_days]
year = 365
[trends]
start_year = 2000
min_year_share = 0.8
confidence = 0.95
decimals = 2
label_chars = 22
label_pad = 0.2
[trends.f]
statistic = "max"
title = "F trend"
unit = "u per decade"
[table]
columns = ["A"]
months = ["JAN"]
[site]
home_region = "a-region"
name = "N"
nav_map = "M"
nav_table = "T"
map_heading = "H"
description = "D"
footer = "F"
source_url = "https://example.test/src"
fonts_url = "https://example.test/fonts"
[http]
user_agent = "test"
timeout_seconds = 5
retry_pauses_seconds = [1, 2]
[sources.a]
base_url = "https://example.test"
min_interval_seconds = 0.5
station_page_url = "https://example.test/{id}"
"""


def test_real_settings_file_loads_with_both_sources_in_display_order():
    assert list(SETTINGS.sources) == ["ndbc", "coops"]
    assert set(SETTINGS.first_year) == {"ndbc", "coops"}
    assert SETTINGS.sources["coops"].no_data_message
    assert "{id}" in SETTINGS.sources["ndbc"].station_page_url


def test_values_are_read_from_the_file(tmp_path):
    p = tmp_path / "settings.toml"
    p.write_text(MINIMAL)
    s = load_settings(p)
    assert (s.screening_max_gap_f, s.screening_min_years) == (10.0, 5)
    assert s.recent_window == timedelta(hours=12) and s.active_window == timedelta(days=30)
    assert s.glance_min_coverage == 0.7 and s.glance_recent_days == 365 and s.glance_statistic == {"f": "mean"}
    assert s.site_name == "N" and s.site_description == "D" and s.glance_summary_features == ("f",) and s.features["f"].summary_subject == "Thing" and s.glance_same_word == "same" and s.features["f"].up_word == "up" and s.trends_label_chars == 22 and s.trends_label_pad == 0.2
    assert s.trends_start_year == 2000 and s.trends["f"].statistic == "max" and s.trends_confidence == 0.95
    assert s.features["f"].glance_unit == " u" and s.chart["span_days"] == {"year": 365} and s.table_months == ("JAN",)
    assert s.first_year == {"a": 1990} and s.home_region == "a-region"
    assert s.sources["a"].min_interval_seconds == 0.5 and s.sources["a"].no_data_message == ""


def test_source_without_a_first_year_is_rejected(tmp_path):
    p = tmp_path / "settings.toml"
    p.write_text(MINIMAL.replace("first_year = { a = 1990 }", "first_year = { }"))
    with pytest.raises(ValueError, match="first_year"):
        load_settings(p)


def test_default_path_is_next_to_the_regions_folder():
    region = ROOT / "config" / "regions" / "northern-atlantic-coast.toml"
    assert default_path(region) == ROOT / "config" / "settings.toml"


def test_glance_statistic_and_features_must_list_the_same_features(tmp_path):
    p = tmp_path / "settings.toml"
    p.write_text(MINIMAL.replace('f = "mean"', 'g = "mean"'))
    with pytest.raises(ValueError):
        load_settings(p)


def test_summary_features_must_be_features(tmp_path):
    p = tmp_path / "settings.toml"
    p.write_text(MINIMAL.replace('summary_features = ["f"]', 'summary_features = ["nope"]'))
    with pytest.raises(ValueError):
        load_settings(p)
