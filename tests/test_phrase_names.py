import math
import random
from pathlib import Path

import pytest

from phrase_names import ADVERBS, DESCRIPTORS, NOUNS, PhraseNames


def test_default_grid_uses_every_combination_across_the_three_banks(grid):
    names = grid.phrase_names
    assert names.radices == (161, 135_301, 312_203)
    assert math.prod(names.radices) == grid.total_cells
    assert math.gcd(names.multiplier, grid.total_cells) == 1
    assert len(NOUNS) == len(set(NOUNS))
    assert len(DESCRIPTORS) == len(set(DESCRIPTORS))
    assert len(ADVERBS) == len(set(ADVERBS))
    word_bank = Path(__file__).resolve().parents[1] / "quirky_bases.txt"
    assert set(NOUNS) <= set(word_bank.read_text(encoding="utf-8").split())


def test_phrase_round_trip_preserves_spelling_and_cell_index(grid):
    rng = random.Random(42)
    candidates = [0, 1, grid.total_cells - 1]
    candidates.extend(rng.randrange(grid.total_cells) for _ in range(250))
    for index in candidates:
        address = grid.cell_index_to_phrase_name(index)
        assert [len(phrase.split()) for phrase in address.split("/")] == [2, 3, 3]
        assert grid.name_to_cell_index(address.upper().replace(" ", "  ")) == index


def test_every_cross_combination_of_sampled_bank_entries_decodes(grid):
    addresses = [grid.cell_index_to_phrase_name(i).split(" / ")
                 for i in (0, 2_718_281, grid.total_cells - 1)]
    address = " / ".join(addresses[i][i] for i in range(3))
    assert grid.cell_index_to_phrase_name(grid.name_to_cell_index(address)) == address


def test_custom_grid_phrase_addresses_exclude_unused_tuples():
    codec = PhraseNames(29)
    assert len({codec.encode(i) for i in range(29)}) == 29
    assert all(codec.decode(codec.encode(i)) == i for i in range(29))
    first, middle, last = codec.encode(0).split(" / ")
    with pytest.raises(ValueError, match="unknown phrase word"):
        codec.decode(f"imaginary turntable / {middle} / {last}")
    with pytest.raises(ValueError, match="three slash-separated phrases"):
        codec.decode(f"{first} / {middle}")


def test_api_returns_phrase_names_and_looks_up_the_legacy_alias(client):
    data = client.get("/api/name?lat=40.7128&lon=-74.006").get_json()
    assert data["legacy_phrase_name"] == "fishing walrus / merrily jumping halibut / steadily applauding boulder"
    assert data["compact_name"] == "clamrotoparthashbubblevo"
    for name in (data["name"], data["compact_name"], "clamroto.parthash.bubblevo"):
        lookup = client.get("/api/lookup", query_string={"name": name})
        assert lookup.status_code == 200
        decoded = lookup.get_json()
        assert (decoded["cell_index"], decoded["name"]) == (data["cell_index"], data["name"])
