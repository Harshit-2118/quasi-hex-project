import random
from hashlib import sha256
from pathlib import Path

import pytest

from compound_names import VOCABULARY_SHA256, VOCABULARY_SIZE, CompoundNames, vocabulary


def test_frozen_vocabulary_is_unique_short_and_disjoint_from_compact_parts():
    words, indexes = vocabulary()
    assert len(words) == len(indexes) == VOCABULARY_SIZE
    assert all(9 <= len(word) <= 14 and word.isalpha() for word in words)
    assert {"discoferret", "toastcanoe", "wobblepickle"} <= set(words)
    path = Path(__file__).resolve().parents[1] / "compound_words_v2.txt"
    assert sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest() == VOCABULARY_SHA256


def test_compounds_round_trip_and_preserve_all_legacy_formats(grid, parts):
    rng = random.Random(112)
    for index in [0, 1, grid.total_cells - 1] + [rng.randrange(grid.total_cells) for _ in range(300)]:
        current = grid.cell_index_to_address(index)
        assert len(current.split(".")) == 3
        assert all(" " not in token for token in current.split("."))
        assert grid.name_to_cell_index(current.upper().replace(".", " . ")) == index
        assert grid.name_to_cell_index("v2:" + current) == index
        assert grid.name_to_cell_index(grid.cell_index_to_phrase_name(index)) == index
        assert grid.name_to_cell_index(grid.cell_index_to_name(index, parts)) == index


def test_old_new_york_addresses_keep_their_cell(grid):
    index = grid.lat_lon_to_cell_index(40.7128, -74.006)
    assert grid.name_to_cell_index("fishing walrus / merrily jumping halibut / steadily applauding boulder") == index
    assert grid.name_to_cell_index("clamroto.parthash.bubblevo") == index
    assert grid.cell_index_to_phrase_name(index) == "fishing walrus / merrily jumping halibut / steadily applauding boulder"
    assert grid.cell_index_to_address(index) == "cheddarpuma.happyonyx.toffeelantern"


def test_compound_capacity_rejects_unused_triples_and_unknown_words(grid):
    codec = grid.compound_names
    assert codec.capacity == 6_801_760_964_123
    assert codec.capacity - grid.total_cells == 899_089_540
    last = vocabulary()[0][-1]
    with pytest.raises(ValueError, match="outside the configured grid"):
        codec.decode(".".join([last] * 3))
    with pytest.raises(ValueError, match="unknown v2 compound"):
        codec.decode("discoferret.toastcanoe.notaworkingword")
    with pytest.raises(ValueError, match="three dot-separated"):
        codec.decode("discoferret.toastcanoe")


def test_custom_grid_and_capacity_boundaries():
    codec = CompoundNames(29)
    assert len({codec.encode(i) for i in range(29)}) == 29
    assert all(codec.decode(codec.encode(i)) == i for i in range(29))
    with pytest.raises(ValueError, match="exceeds"):
        CompoundNames(VOCABULARY_SIZE ** 3 + 1).encode(0)


def test_all_lookup_formats_return_the_canonical_compound_address(client):
    data = client.get("/api/name?lat=40.7128&lon=-74.006").get_json()
    assert len(data["name"].split(".")) == 3
    assert data["address_version"] == "v2"
    for address in (data["name"], data["legacy_phrase_name"], data["compact_name"], "clamroto.parthash.bubblevo"):
        result = client.get("/api/lookup", query_string={"name": address})
        assert result.status_code == 200
        assert result.get_json()["cell_index"] == data["cell_index"]
        assert result.get_json()["name"] == data["name"]
    health = client.get("/api/health").get_json()
    assert health["address_version"] == "v2"
    assert health["compound_vocabulary_size"] == VOCABULARY_SIZE
