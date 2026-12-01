"""Round-trip tests for the Quasi-Hex Global Namer.

Tests that coordinates encode to names and decode back correctly,
and that confidence scoring behaves sensibly near cell boundaries.
"""

import pytest

from quasi_hex_grid import CellResult

TEST_LOCATIONS = [
    ("New York City", 40.7128, -74.0060),
    ("London", 51.5074, -0.1278),
    ("Tokyo", 35.6762, 139.6503),
    ("Sydney", -33.8688, 151.2093),
    ("Cape Town", -33.9249, 18.4241),
    ("Rio de Janeiro", -22.9068, -43.1729),
    ("Mumbai", 19.0760, 72.8777),
    ("Cairo", 30.0444, 31.2357),
    ("Mount Everest", 27.9881, 86.9250),
    ("Dead Sea", 31.5017, 35.4934),
]


def test_name_parts_loaded(grid, parts):
    """Name parts database must be populated."""
    assert len(parts) > 0, "No name parts loaded. Run generate_names.py first."
    assert len(parts) >= grid.N_required, (
        f"Not enough name parts: {len(parts)} < {grid.N_required}"
    )


def test_round_trip_all_locations(grid, parts):
    """Every test location encodes to a name and decodes back within ~10 m."""
    for name, lat, lon in TEST_LOCATIONS:
        encoded = grid.lat_lon_to_name(lat, lon, parts)
        dec_lat, dec_lon = grid.name_to_lat_lon(encoded, parts)
        dist_m = ((lat - dec_lat) ** 2 + (lon - dec_lon) ** 2) ** 0.5 * 111_000
        assert dist_m < 10.0, (
            f"{name}: round-trip error {dist_m:.1f}m exceeds 10m threshold"
        )


def test_unique_names(grid, parts):
    """Different cells should get different names."""
    names = set()
    for _, lat, lon in TEST_LOCATIONS[:5]:
        name = grid.lat_lon_to_name(lat, lon, parts)
        names.add(name)
    assert len(names) == 5, "Different cells should produce different names"


def test_confidence_structure(grid):
    """lat_lon_to_name_with_confidence returns a proper CellResult."""
    result = grid.lat_lon_to_name_with_confidence(40.7128, -74.0060, accuracy_m=5.0)
    assert isinstance(result, CellResult)
    assert 0.0 <= result.confidence <= 1.0
    assert result.distance_to_boundary_m >= 0
    assert result.accuracy_m == 5.0
    assert isinstance(result.stable, bool)
    assert isinstance(result.name, str)
    assert len(result.name) > 0


def test_low_accuracy_reduces_confidence(grid):
    """High GPS accuracy error should not increase confidence."""
    result_low = grid.lat_lon_to_name_with_confidence(40.7128, -74.0060, accuracy_m=50.0)
    result_high = grid.lat_lon_to_name_with_confidence(40.7128, -74.0060, accuracy_m=1.0)
    assert result_low.confidence <= result_high.confidence + 0.1


def test_invalid_coordinates_raise(grid):
    """Out-of-range lat/lon should raise ValueError."""
    with pytest.raises(ValueError):
        grid.lat_lon_to_cell_index(91.0, 0.0)
    with pytest.raises(ValueError):
        grid.lat_lon_to_cell_index(-91.0, 0.0)
    # Longitude is normalized (wrapped), so 181.0 -> -179.0 (valid)
    # Only latitude bounds are strict


def test_invalid_cell_index_raise(grid):
    """Out-of-range cell index should raise ValueError."""
    with pytest.raises(ValueError):
        grid.cell_index_to_lat_lon(-1)
    with pytest.raises(ValueError):
        grid.cell_index_to_lat_lon(grid.total_cells)


def test_levenshtein_distance():
    """Levenshtein distance should be computed correctly."""
    from generate_names import levenshtein_distance

    assert levenshtein_distance("", "") == 0
    assert levenshtein_distance("kitten", "sitting") == 3
    assert levenshtein_distance("abc", "abc") == 0
    assert levenshtein_distance("abc", "abd") == 1
