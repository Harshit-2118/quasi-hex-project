"""Dictionary integrity tests.

The name dictionary must be:
  * large enough to address every cell on Earth,
  * prefix-free (so names are uniquely decodable),
  * paired with a scramble prime that is coprime with n^parts.
"""

import math
import random

import pytest


def test_dictionary_is_prefix_free(parts):
    """No part may be a proper prefix of another — this is what makes
    every 3-part name decomposable in exactly one way."""
    part_set = set(parts)
    min_length = min(map(len, parts))
    violations = [
        (p[:L], p)
        for p in parts
        for L in range(min_length, len(p))
        if p[:L] in part_set
    ]
    assert not violations, f"{len(violations)} prefix collisions, e.g. {violations[:3]}"


def test_dictionary_sizes(parts):
    """Part count, lengths and addressable space."""
    assert len(parts) >= 18_947
    assert all(6 <= len(p) <= 8 for p in parts)
    assert len(set(parts)) == len(parts), "duplicate parts in dictionary"
    # 18947^3 must cover every cell
    assert len(parts) ** 3 >= 6_800_861_874_583


def test_dictionary_alphabetical_diversity(parts):
    """Names should span the alphabet, not cluster on a/b-words."""
    first_letters = {p[0] for p in parts}
    assert len(first_letters) >= 20, (
        f"only {len(first_letters)} distinct first letters — names would be too similar"
    )


def test_scramble_prime_is_coprime(parts):
    """The scramble multiplier must be invertible mod n^parts, otherwise
    encoding would not be reversible."""
    from quasi_hex_grid import QuasiHexGrid

    n = len(parts)
    modulus = n ** 3
    assert math.gcd(QuasiHexGrid.SCRAMBLE_PRIME, modulus) == 1


def test_encode_decode_random_cells(grid, parts):
    """200 random cells round-trip exactly (index -> name -> index)."""
    rng = random.Random(42)
    for _ in range(200):
        idx = rng.randrange(grid.total_cells)
        name = grid.cell_index_to_name(idx, parts)
        assert grid.name_to_cell_index(name, parts) == idx


def test_nearby_cells_get_different_names(grid, parts):
    """Adjacent cells must scramble to unrelated names (core safety
    feature: similar locations never get confusingly similar names)."""
    idx = grid.lat_lon_to_cell_index(40.7128, -74.0060)
    name_a = grid.cell_index_to_name(idx, parts)
    name_b = grid.cell_index_to_name(idx + 1, parts)
    assert name_a != name_b
    # The three parts of neighbouring names should differ in most positions
    diffs = sum(a != b for a, b in zip(name_a, name_b, strict=False))
    assert diffs >= 6, f"neighbouring names too similar: {name_a} vs {name_b}"


def test_name_normalization(grid, parts):
    """Names decode regardless of case, spaces, dots and hyphens."""
    name = grid.lat_lon_to_name(40.7128, -74.0060, parts)
    expected = grid.name_to_cell_index(name, parts)
    fancy = f"{name[:8]}. {name[8:16].upper()}-{name[16:]}"
    assert grid.name_to_cell_index(fancy, parts) == expected


def test_unknown_name_rejected(grid, parts):
    with pytest.raises(ValueError):
        grid.name_to_cell_index("zzzzzzzzzzzzzzzzzzzzzzzz", parts)
    with pytest.raises(ValueError):
        grid.name_to_cell_index("short", parts)


def test_dictionary_meta_version():
    """The DB records its dictionary version and seed (reproducibility)."""
    import sqlite3

    conn = sqlite3.connect("quasi_hex_names.db")
    try:
        meta = dict(conn.execute("SELECT key, value FROM meta").fetchall())
    finally:
        conn.close()
    assert meta.get("dict_version") == "v1"
    assert meta.get("seed") == "42"
    assert int(meta.get("part_count", 0)) >= 18_947
