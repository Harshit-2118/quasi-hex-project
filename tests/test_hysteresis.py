"""Tests for GPS confidence scoring and cell-boundary hysteresis."""

from quasi_hex_grid import TrackingEncoder


def test_stable_far_from_boundary(grid):
    """A point deep inside a cell with good GPS accuracy is stable."""
    # Cell centers are guaranteed to be at least half the cell from an edge.
    center_lat, center_lon = grid.cell_index_to_lat_lon(
        grid.lat_lon_to_cell_index(40.7128, -74.0060)
    )
    result = grid.lat_lon_to_name_with_confidence(center_lat, center_lon, accuracy_m=1.0)
    assert result.stable
    assert result.confidence > 0.5


def test_unstable_at_boundary(grid):
    """A point essentially on a cell edge is flagged unstable."""
    lat, lon = grid.cell_index_to_lat_lon(
        grid.lat_lon_to_cell_index(40.7128, -74.0060)
    )
    # Jump to just before the next row boundary (lat_step tall rows).
    edge_lat = lat + grid.lat_step * 0.4999
    result = grid.lat_lon_to_name_with_confidence(edge_lat, lon, accuracy_m=50.0)
    assert result.confidence <= 0.6


def test_hysteresis_holds_cell_across_wobble(grid):
    """A GPS fix wobbling across an edge must keep its name (Schmitt trigger)."""
    encoder = TrackingEncoder(grid, accuracy_m=5.0)

    lat, lon = grid.cell_index_to_lat_lon(
        grid.lat_lon_to_cell_index(40.7128, -74.0060)
    )
    first = encoder.update(lat, lon, accuracy_m=1.0)
    assert first.stable

    # Cross slightly into the neighbouring row and come back repeatedly.
    held = {first.name}
    for delta in (0.4999, 0.5001, 0.4999, 0.5001):
        result = encoder.update(lat + grid.lat_step * delta, lon)
        held.add(result.name)
    # The wobble must NOT flip between two names.
    assert len(held) == 1, f"name flipped during edge wobble: {held}"


def test_hysteresis_releases_when_deep_in_new_cell(grid):
    """Moving well inside the neighbouring cell must adopt the new name."""
    encoder = TrackingEncoder(grid, accuracy_m=1.0)
    lat, lon = grid.cell_index_to_lat_lon(
        grid.lat_lon_to_cell_index(40.7128, -74.0060)
    )
    first = encoder.update(lat, lon)

    # Three rows north is far beyond the hysteresis buffer (~26 m).
    far = lat + grid.lat_step * 3
    moved = encoder.update(far, lon)
    assert moved.cell_index != first.cell_index
    assert moved.stable


def test_hysteresis_ignores_teleports(grid):
    """A large jump (repositioning) must not stick to the old cell."""
    encoder = TrackingEncoder(grid, accuracy_m=5.0)
    first = encoder.update(40.7128, -74.0060)

    # 100 km away — must encode the NEW location normally.
    result = encoder.update(41.6128, -74.0060)
    assert result.cell_index != first.cell_index
    assert abs(result.lat - 41.6128) < 0.001


def test_tracking_encoder_reset(grid):
    encoder = TrackingEncoder(grid)
    encoder.update(40.7128, -74.0060)
    assert encoder.current_cell_index is not None
    encoder.reset()
    assert encoder.current_cell_index is None
