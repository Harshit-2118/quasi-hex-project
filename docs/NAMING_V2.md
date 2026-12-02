# Naming v2: three quirky compounds

The canonical address is now three compound tokens separated by dots. The
New York sample (`40.7128, -74.0060`) is:

```text
cheddarpuma.happyonyx.toffeelantern
```

The same cell still accepts `fishing walrus / merrily jumping halibut /
steadily applauding boulder` and `clamrotoparthashbubblevo`, including the
dotted compact alias. Grid geometry, cell indexes and all v1 assignments
remain unchanged.

## Frozen vocabulary

`compound_words_v2.txt` contains **18,947 distinct compounds**, each 9–14
ASCII letters. The recipe combines the 375 frozen v1 nouns plus `ferret`
with playful prefixes listed in `tools/build_compound_vocabulary.py`.
Examples include `discoferret`, `toastcanoe` and `wobblepickle`.

The recipe removes identical prefix/root pairs and duplicate spellings,
filters length, ranks candidates by a fixed SHA-256 rule, retains the three
example compounds and freezes the selected words in sorted order. The
loader verifies the normalized-LF vocabulary hash:

```text
e4c1a8383c6ebd2c118419cdb8222b34a2fa94b376f8be027c2913f602d04fd3
```

Run `python -m tools.build_compound_vocabulary --check` to reproduce it.
The recipe refuses to overwrite a different existing bank. Roots and recipe
are included under the repository's MIT license; no external word API is
required. The 18,947 generated combinations have not each been human reviewed
or proven memorable. Pronunciation, recall, transcription and similarity
testing remain future work. Three compounds still contain several spoken
root words; the shorter written form is not proof of better spoken recall.

## Encoding and honest capacity accounting

Reversible multiplication permutes the same cell indexes. Three base-18,947
digits select words. The default multiplier is 1,000,033; decoding validates
words, rejects unused triples and applies its modular inverse.

```text
18,947³ = 6,801,760,964,123 potential triples
default cells = 6,800,861,874,583
unused = 899,089,540 triples, approximately 0.01322%
utilization = approximately 99.98678%
```

V2 assigns every cell uniquely, but does not use every possible triple.
The exact **100%** Cartesian-product utilization claim applies only to the
preserved v1 phrase banks. Spare capacity is not general typo protection;
many word substitutions still resolve to another cell.

The existing 1,440-root base alone cannot provide three-word names for this
grid. At least 18,947 choices per token are needed. Compounds supply those
choices from a smaller set of roots without v1's adverbs.

## Compatibility and interfaces

- A v2 address has three dotted compounds. Its minimum joined length is 27
  letters, exceeding default compact v1's maximum 24, so the dotted formats
  remain distinguishable. An optional `v2:` prefix is accepted on lookup.
- Slash phrases use the frozen v1 decoder. Compact aliases retain their
  decoder. Lookup returns the canonical v2 address for the same cell.
- New Python helpers `cell_index_to_address` and `lat_lon_to_address` produce
  v2. Existing phrase and compact helper methods retain their behavior.
- API/CLI `name`, CSV/GeoJSON and dwell reports use v2. Encoding/lookup JSON
  also exposes `legacy_phrase_name`, `compact_name` and `address_version`.
  Consumers assuming slash-separated `name` values must update presentation.
- Health metadata reports v2 vocabulary size/capacity separately from the
  preserved v1 phrase and dictionary versions.
- Custom grids beyond v2 capacity receive a clear error when encoding.

Tests cover the frozen bank, a pinned sample address, random/boundary round
trips, legacy alias formats, unused triples, custom grids and API lookup.
Docker smoke checks exercise both current and v1 lookup.

The repository includes v2. The separately deployed Render demo remains on
v1 until a manual deployment; auto-deploy is off. Older screenshots and the
walkthrough show v1 naming and remain historical UI demonstrations.
