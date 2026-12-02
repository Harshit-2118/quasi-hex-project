"""Frozen, reversible three-compound addresses (format v2)."""

import math
from functools import lru_cache
from hashlib import sha256
from pathlib import Path

ADDRESS_VERSION = "v2"
VOCABULARY_SIZE = 18_947
VOCABULARY_SHA256 = "e4c1a8383c6ebd2c118419cdb8222b34a2fa94b376f8be027c2913f602d04fd3"


@lru_cache(maxsize=1)
def vocabulary():
    # Git may check text out with CRLF on Windows. IDs use canonical LF bytes.
    data = Path(__file__).with_name("compound_words_v2.txt").read_bytes().replace(b"\r\n", b"\n")
    if sha256(data).hexdigest() != VOCABULARY_SHA256:
        raise ValueError("v2 compound vocabulary changed; restore the frozen file")
    words = tuple(data.decode("ascii").splitlines())
    if (len(words) != VOCABULARY_SIZE or len(set(words)) != VOCABULARY_SIZE
            or any(not w.isalpha() or not w.islower() or not 9 <= len(w) <= 14 for w in words)):
        raise ValueError("invalid v2 compound vocabulary")
    return words, {word: i for i, word in enumerate(words)}


class CompoundNames:
    """Use a dense subset of the three-token vocabulary product, preserving cells."""

    def __init__(self, total_cells):
        if not isinstance(total_cells, int) or isinstance(total_cells, bool) or total_cells <= 0:
            raise ValueError("cell count must be a positive integer")
        self.total_cells = total_cells
        self.capacity = VOCABULARY_SIZE ** 3
        self.multiplier = 1_000_033
        while math.gcd(self.multiplier, total_cells) != 1:
            self.multiplier += 2
        self.inverse = pow(self.multiplier, -1, total_cells)

    def _check_capacity(self):
        if self.total_cells > self.capacity:
            raise ValueError("configured grid exceeds v2 compound capacity")

    def encode(self, index):
        self._check_capacity()
        if not isinstance(index, int) or isinstance(index, bool) or not 0 <= index < self.total_cells:
            raise ValueError("cell index is outside the configured grid")
        words, _ = vocabulary()
        first, last = divmod(index * self.multiplier % self.total_cells, VOCABULARY_SIZE)
        first, middle = divmod(first, VOCABULARY_SIZE)
        return ".".join(words[i] for i in (first, middle, last))

    def decode(self, address):
        self._check_capacity()
        value = address.strip().lower()
        if value.startswith("v2:"):
            value = value[3:]
        tokens = [token.strip() for token in value.split(".")]
        if len(tokens) != 3:
            raise ValueError("expected three dot-separated compound names")
        _, indexes = vocabulary()
        number = 0
        for token in tokens:
            if token not in indexes:
                raise ValueError(f"unknown v2 compound name: {token}")
            number = number * VOCABULARY_SIZE + indexes[token]
        if number >= self.total_cells:
            raise ValueError("compound address is outside the configured grid")
        return number * self.inverse % self.total_cells
