"""Settings shared by every region: config/settings.toml."""
import tomllib
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path


@dataclass(frozen=True)
class Source:
    base_url: str
    min_interval_seconds: float
    station_page_url: str
    no_data_message: str = ""


@dataclass(frozen=True)
class Feature:
    title: str
    unit: str
    glance_title: str
    glance_unit: str
    up_word: str
    down_word: str


@dataclass(frozen=True)
class TrendPlot:
    statistic: str
    title: str
    unit: str


@dataclass(frozen=True)
class Settings:
    screening_max_gap_f: float
    screening_min_years: int
    screening_daily_max_gap: dict  # feature -> gap in the feature's unit
    screening_hourly_spike_gap: dict  # feature -> gap in the feature's unit
    recent_window: timedelta
    active_window: timedelta
    first_year: dict
    overlap_days: int
    hourly_stats_pool_days: int
    hourly_stats_min_values: int
    hourly_auto_weeks: int
    by_year_min_coverage: float
    glance_recent_days: int
    glance_baseline_days: int
    glance_min_coverage: float
    glance_decimals: int
    glance_same_word: str
    glance_statistic: dict  # feature -> "mean" or "max"
    features: dict  # feature -> Feature, in display order
    chart: dict  # the [chart] section as read (colours, line widths, minimum years, span_days)
    trends_start_year: int
    trends_min_year_share: float
    trends_confidence: float
    trends_decimals: int
    trends_label_chars: int
    trends_label_pad: float
    trends: dict  # feature -> TrendPlot, in display order
    table_title: str
    table_columns: tuple
    table_months: tuple
    water_level_recheck_days: int
    home_region: str
    site_name: str
    site_nav_map: str
    site_nav_station: str
    site_nav_table: str
    site_map_heading: str
    site_map_lede: str
    site_description: str
    site_footer: str
    site_source_url: str
    site_url: str
    site_fonts_url: str
    user_agent: str
    timeout_seconds: float
    retry_pauses: tuple
    sources: dict  # name -> Source, in display order


def default_path(region_path):
    """config/settings.toml next to the config/regions/ folder that holds the region file."""
    return Path(region_path).parent.parent / "settings.toml"


def load_settings(path) -> Settings:
    data = tomllib.loads(Path(path).read_text(encoding="utf-8"))
    sources = {name: Source(**values) for name, values in data["sources"].items()}
    first_year = dict(data["history"]["first_year"])
    missing = set(sources) - set(first_year)
    if missing:
        raise ValueError(f"history.first_year has no entry for: {sorted(missing)}")
    features = {name: Feature(**values) for name, values in data["features"].items()}
    if set(features) != set(data["glance"]["statistic"]):
        raise ValueError("glance.statistic and features must list the same features")
    return Settings(
        screening_max_gap_f=float(data["screening"]["max_gap_f"]),
        screening_min_years=int(data["screening"]["min_years"]),
        screening_daily_max_gap={k: float(v) for k, v in data["screening"]["daily_max_gap"].items()},
        screening_hourly_spike_gap={k: float(v) for k, v in data["screening"]["hourly_spike_gap"].items()},
        recent_window=timedelta(hours=data["display"]["recent_window_hours"]),
        active_window=timedelta(days=data["history"]["active_window_days"]),
        first_year=first_year,
        overlap_days=int(data["daily"]["overlap_days"]),
        hourly_stats_pool_days=int(data["hourly"]["stats_pool_days"]),
        hourly_stats_min_values=int(data["hourly"]["stats_min_values"]),
        hourly_auto_weeks=int(data["hourly"]["auto_weeks"]),
        by_year_min_coverage=float(data["byyear"]["min_coverage"]),
        glance_recent_days=int(data["glance"]["recent_days"]),
        glance_baseline_days=int(data["glance"]["baseline_days"]),
        glance_min_coverage=float(data["glance"]["min_coverage"]),
        glance_decimals=int(data["glance"]["decimals"]),
        glance_same_word=data["glance"]["same_word"],
        glance_statistic=dict(data["glance"]["statistic"]),
        features=features,
        chart=data["chart"],
        trends_start_year=int(data["trends"]["start_year"]),
        trends_min_year_share=float(data["trends"]["min_year_share"]),
        trends_confidence=float(data["trends"]["confidence"]),
        trends_decimals=int(data["trends"]["decimals"]),
        trends_label_chars=int(data["trends"]["label_chars"]),
        trends_label_pad=float(data["trends"]["label_pad"]),
        trends={k: TrendPlot(**v) for k, v in data["trends"].items() if isinstance(v, dict)},
        table_title=data["table"]["title"],
        table_columns=tuple(data["table"]["columns"]),
        table_months=tuple(data["table"]["months"]),
        water_level_recheck_days=int(data["daily"]["water_level_recheck_days"]),
        home_region=data["site"]["home_region"],
        site_name=data["site"]["name"],
        site_nav_map=data["site"]["nav_map"],
        site_nav_station=data["site"]["nav_station"],
        site_nav_table=data["site"]["nav_table"],
        site_map_heading=data["site"]["map_heading"],
        site_map_lede=data["site"]["map_lede"],
        site_description=data["site"]["description"],
        site_footer=data["site"]["footer"],
        site_source_url=data["site"]["source_url"],
        site_url=data["site"]["url"].rstrip("/"),
        site_fonts_url=data["site"]["fonts_url"],
        user_agent=data["http"]["user_agent"],
        timeout_seconds=data["http"]["timeout_seconds"],
        retry_pauses=tuple(float(x) for x in data["http"]["retry_pauses_seconds"]),
        sources=sources,
    )
