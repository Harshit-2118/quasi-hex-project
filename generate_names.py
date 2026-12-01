"""
generate_names.py — builds the name-part dictionary (quasi_hex_names.db).

How the dictionary is built
---------------------------
1. Load quirky base words from ``quirky_bases.txt`` (3-8 letters, a-z).
2. Fuse pairs of words (``word_a + word_b`` truncated to ``max_part_length``)
   into candidate parts of ``min_part_length..max_part_length`` characters.
3. Select a **prefix-free** subset: no part is a prefix of another. A
   prefix-free code is uniquely decodable, so every 3-part name decomposes
   in exactly one way — lookups can never be ambiguous (see docs/DESIGN.md).
4. Sample the required number of parts with a *seeded* RNG so the whole
   alphabet is represented (instead of always picking a/b-words first) and
   the dictionary is reproducible.
5. Store parts plus metadata (version, seed, word count) in SQLite.

Names are tied to a dictionary version (``DICT_VERSION`` in
quasi_hex_grid.py). Regenerating with a different word list, length limits
or seed produces an INCOMPATIBLE dictionary: every cell on Earth gets
different names. That is why the build is guarded by a confirmation prompt.

Usage:
  python generate_names.py                 # prompt if a DB already exists
  python generate_names.py --force         # overwrite without asking
  python generate_names.py --seed 123      # custom, reproducible dictionary
"""

from __future__ import annotations

import argparse
import random
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

from quasi_hex_grid import DICT_VERSION, QuasiHexGrid, __version__

QUIRKY_FILE = Path(__file__).with_name("quirky_bases.txt")
DB_FILE = Path(__file__).with_name("quasi_hex_names.db")
CONFIG_FILE = Path(__file__).with_name("config.yaml")

DEFAULT_SEED = 42
DEFAULT_MIN_LEN = 6
DEFAULT_MAX_LEN = 8


def levenshtein_distance(s1: str, s2: str) -> int:
    """Compute the Levenshtein (edit) distance between two strings.

    Kept as a utility for future confusable-name filtering (see README
    roadmap) and used by the test suite.
    """
    if len(s1) < len(s2):
        return levenshtein_distance(s2, s1)
    if len(s2) == 0:
        return len(s1)

    previous_row = range(len(s2) + 1)
    for i, c1 in enumerate(s1):
        current_row = [i + 1]
        for j, c2 in enumerate(s2):
            insertions = previous_row[j + 1] + 1
            deletions = current_row[j] + 1
            substitutions = previous_row[j] + (c1 != c2)
            current_row.append(min(insertions, deletions, substitutions))
        previous_row = current_row

    return previous_row[-1]


def load_quirky_words(path: Path = QUIRKY_FILE) -> list:
    """Load, validate and deduplicate the quirky base words."""
    try:
        with open(path, encoding="utf-8") as f:
            raw = [line.strip().lower() for line in f if line.strip()]
    except FileNotFoundError:
        print(f"ERR Could not find {path.name}")
        return []

    seen: set[str] = set()
    words: list[str] = []
    invalid = 0
    for w in raw:
        if not (w.isascii() and w.isalpha() and 3 <= len(w) <= 8):
            invalid += 1
            continue
        if w not in seen:
            seen.add(w)
            words.append(w)

    if invalid:
        print(f"Skipped {invalid} invalid entries (must be 3-8 letters, a-z only)")
    if not words:
        print(f"ERR {path.name} is empty.")
        return []
    print(f"Loaded {len(words):,} quirky words from {path.name}")
    return words


def build_candidate_pool(words: list, min_len: int, max_len: int, rng: random.Random) -> set[str]:
    """Fuse word pairs into unique candidate parts (truncated to max_len)."""
    pool: set[str] = set()
    n = len(words)

    # Deterministic pass over all ordered pairs (i, j).
    for i in range(n):
        wi = words[i]
        for j in range(n):
            fused = f"{wi}{words[j]}"[:max_len]
            if min_len <= len(fused) <= max_len:
                pool.add(fused)

    # Random pass — adds variety beyond the deterministic pair order.
    attempts = 0
    while len(pool) < n * n and attempts < 200_000:
        fused = f"{rng.choice(words)}{rng.choice(words)}"[:max_len]
        if min_len <= len(fused) <= max_len:
            pool.add(fused)
        attempts += 1

    print(f"   Fusion produced {len(pool):,} unique candidate parts")
    return pool


def select_prefix_free(pool: set[str], min_len: int) -> list[str]:
    """Greedily select a prefix-free subset from the candidate pool.

    Candidates are scanned in sorted order: a part's possible prefixes
    always sort *before* it, so skipping any candidate that extends an
    already-kept part yields a prefix-free set by construction.
    """
    kept: list[str] = []
    kept_set: set[str] = set()
    for cand in sorted(pool):
        is_free = True
        for length in range(min_len, len(cand)):
            if cand[:length] in kept_set:
                is_free = False
                break
        if is_free:
            kept.append(cand)
            kept_set.add(cand)
    print(f"   Prefix-free selection keeps {len(kept):,} of {len(pool):,} candidates")
    return kept


def generate_name_parts(
    words: list,
    needed: int,
    min_len: int = DEFAULT_MIN_LEN,
    max_len: int = DEFAULT_MAX_LEN,
    seed: int = DEFAULT_SEED,
) -> list:
    """Generate `needed` unique, prefix-free, alphabetically diverse parts."""
    print(f"Generating {needed:,} unique prefix-free name parts (seed={seed})...")
    rng = random.Random(seed)

    pool = build_candidate_pool(words, min_len, max_len, rng)
    prefix_free = select_prefix_free(pool, min_len)

    if len(prefix_free) < needed:
        print(
            f"ERR Only {len(prefix_free):,} prefix-free parts available, "
            f"but {needed:,} are needed. Add more words to quirky_bases.txt "
            f"or widen the length limits."
        )
        return []

    # Seed-sampled (not alphabetical-first) selection so names span a-z.
    parts = sorted(rng.sample(prefix_free, needed))
    print(f"Selected {len(parts):,} diverse name parts")
    return parts


def save_to_database(
    parts: list,
    db_path: Path = DB_FILE,
    seed: int = DEFAULT_SEED,
    word_count: int = 0,
) -> None:
    """Replace the name_parts table and stamp dictionary metadata."""
    conn = sqlite3.connect(str(db_path))
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS name_parts (
            id INTEGER PRIMARY KEY,
            part_text TEXT UNIQUE NOT NULL
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS meta (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )
    """)
    cursor.execute("DELETE FROM name_parts")
    cursor.execute("DELETE FROM meta")
    cursor.executemany(
        "INSERT INTO name_parts (id, part_text) VALUES (?, ?)",
        [(idx, name) for idx, name in enumerate(parts)],
    )
    cursor.executemany(
        "INSERT INTO meta (key, value) VALUES (?, ?)",
        [
            ("dict_version", DICT_VERSION),
            ("part_count", str(len(parts))),
            ("seed", str(seed)),
            ("word_count", str(word_count)),
            ("generator", f"generate_names.py {__version__}"),
            ("generated_at", datetime.now(timezone.utc).isoformat(timespec="seconds")),
        ],
    )
    conn.commit()
    conn.close()
    print(f"Saved {len(parts):,} name parts to {db_path.name}")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Build the Quasi-Hex name-part dictionary."
    )
    parser.add_argument("--force", "--yes", "-y", action="store_true",
                        help="overwrite an existing dictionary without asking")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED,
                        help=f"RNG seed for reproducible dictionaries (default: {DEFAULT_SEED})")
    parser.add_argument("--words", type=Path, default=QUIRKY_FILE,
                        help="path to the base words file")
    parser.add_argument("--db", type=Path, default=DB_FILE,
                        help="path to the SQLite dictionary to write")
    parser.add_argument("--min-len", type=int, default=DEFAULT_MIN_LEN,
                        help="minimum length of a fused name part (default: 6)")
    parser.add_argument("--max-len", type=int, default=DEFAULT_MAX_LEN,
                        help="maximum length of a fused name part (default: 8)")
    args = parser.parse_args()

    if args.min_len < 3 or args.max_len > 8 or args.min_len >= args.max_len:
        print("ERR --min-len must be >= 3, --max-len <= 8, and min < max.")
        return 1

    if args.db.exists() and not args.force:
        print(f"WARNING: {args.db.name} already exists.")
        print("Regenerating REPLACES the dictionary — every cell gets new names,")
        print("and existing names (links, QR codes, notes) will stop resolving.")
        answer = input("Continue anyway? [y/N] ").strip().lower()
        if answer not in ("y", "yes"):
            print("Aborted. (Use --force to skip this prompt.)")
            return 0

    print("Starting name generation...\n")

    # Grid parameters determine how many parts are required.
    grid = QuasiHexGrid(db_path=str(args.db))
    words = load_quirky_words(args.words)
    if not words:
        return 1

    needed = grid.N_required
    print(f"Grid needs {needed:,} name parts "
          f"(N_required = ceil({grid.total_cells:,} ** (1/{grid.parts_per_name})))\n")

    parts = generate_name_parts(
        words,
        needed,
        min_len=args.min_len,
        max_len=args.max_len,
        seed=args.seed,
    )
    if not parts:
        return 1

    save_to_database(parts, args.db, seed=args.seed, word_count=len(words))

    addressable = len(parts) ** grid.parts_per_name
    print("\nNAME GENERATION COMPLETE!")
    print(f"Dictionary version:    {DICT_VERSION} (seed {args.seed})")
    print(f"Generated:             {len(parts):,} unique prefix-free name parts")
    print(f"Can name:              {addressable:,} locations "
          f"({addressable / grid.total_cells * 100:.2f}% coverage)")
    print(f"Grid cells:            {grid.total_cells:,}")
    print("Ready for lat/lon <-> name encoding.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
