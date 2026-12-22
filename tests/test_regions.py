from pathlib import Path

import pytest
from helpers import SETTINGS

from coastal_water_temp.regions import load_region

REGION = Path(__file__).parent.parent / "config" / "regions" / "northern-atlantic-coast.toml"


def write(tmp_path, body):
    p = tmp_path / "r.toml"
    p.write_text(body, encoding="utf-8")
    return p


def test_region_has_33_stations():
    r = load_region(REGION, SETTINGS)
    assert r.title == "New England"
    assert r.timezone == "America/New_York"
    assert len(r.stations) == 33


def test_order_is_ndbc_first_then_coops_ascending():
    stations = load_region(REGION, SETTINGS).stations
    ndbc = [s.id for s in stations if s.source == "ndbc"]
    coops = [s.id for s in stations if s.source == "coops"]
    assert [s.id for s in stations] == ndbc + coops  # NDBC first
    assert ndbc == sorted(i for i in ndbc if i.isdigit()) + ["BUZM3"]  # numbers before letters
    assert coops == sorted(coops) and len(ndbc) == 18 and len(coops) == 15


def test_second_region_loads_from_config_only_and_is_sorted(tmp_path):
    p = write(tmp_path, '''
id = "dummy"
title = "Dummy Coast"
timezone = "America/Chicago"
[[stations]]
id = "9999999"
source = "coops"
name = "B"
lat = 41.0
lon = -70.0
[[stations]]
id = "44999"
source = "ndbc"
name = "A"
lat = 41.0
lon = -70.0
[[stations]]
id = "1111111"
source = "coops"
name = "C"
lat = 41.0
lon = -70.0
''')
    r = load_region(p, SETTINGS)
    assert [s.id for s in r.stations] == ["44999", "1111111", "9999999"]


def test_unknown_source_rejected(tmp_path):
    p = write(tmp_path, 'id="x"\ntitle="X"\ntimezone="UTC"\n[[stations]]\nid="1"\nsource="foo"\nname="n"\nlat=41\nlon=-70\n')
    with pytest.raises(ValueError, match="unknown source"):
        load_region(p, SETTINGS)


def test_duplicate_id_rejected(tmp_path):
    s = '[[stations]]\nid="1"\nsource="ndbc"\nname="n"\nlat=41\nlon=-70\n'
    p = write(tmp_path, 'id="x"\ntitle="X"\ntimezone="UTC"\n' + s + s)
    with pytest.raises(ValueError, match="duplicate"):
        load_region(p, SETTINGS)


def test_unknown_time_zone_rejected(tmp_path):
    p = write(tmp_path, 'id="x"\ntitle="X"\ntimezone="Mars/Olympus"\n[[stations]]\nid="1"\nsource="ndbc"\nname="n"\nlat=41\nlon=-70\n')
    with pytest.raises(ValueError, match="time zone"):
        load_region(p, SETTINGS)


def test_station_needs_latitude_and_longitude(tmp_path):
    p = write(tmp_path, 'id="x"\ntitle="X"\ntimezone="UTC"\n[[stations]]\nid="1"\nsource="ndbc"\nname="n"\n')
    with pytest.raises(ValueError, match="lat and lon"):
        load_region(p, SETTINGS)


def test_real_region_coordinates_are_in_the_northern_atlantic():
    for s in load_region(REGION, SETTINGS).stations:
        assert 40 < s.lat < 46 and -74 < s.lon < -66, s.id
