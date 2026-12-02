"""Reproduce the frozen v2 candidate bank without overwriting existing addresses."""
import argparse
import hashlib
from pathlib import Path

from phrase_names import NOUNS


def bank_bytes():
    prefixes = """bongo boogie bubble bumble burble butter cackle candy cheddar chuckle
    cookie cosmic dapper dinky disco dizzy doodle dreamy fizzy floppy fluffy funky
    fuzzy giggle glitter goofy grumpy happy hiccup jelly jolly jumbo kooky loopy
    lucky magic mango marshy mellow merry mochi moon noodle nutty oddball peppy
    pickle pogo polka poppy pudgy puffy quirky rumba salsa sassy silly skippy
    snazzy snicker snorkel snort sparkle sprout squiggle squishy tango tippy toast
    toffee tumble twinkle wacky waffle wiggle wobble wonky zany zigzag zippy""".split()
    roots = (*NOUNS, "ferret")
    candidates = {prefix + root for prefix in prefixes for root in roots
                  if prefix != root and 9 <= len(prefix + root) <= 14}
    required = {"discoferret", "toastcanoe", "wobblepickle"}
    ranked = sorted(candidates - required, key=lambda word: hashlib.sha256(
        ("quasi-compound-v2:" + word).encode()).digest())
    words = sorted(required | set(ranked[:18947-len(required)]))
    assert len(words) == 18947, len(candidates)
    return ("\n".join(words) + "\n").encode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Check the frozen bank without writing")
    args = parser.parse_args()
    output = Path(__file__).resolve().parents[1] / "compound_words_v2.txt"
    content = bank_bytes()
    if output.exists():
        if output.read_bytes().replace(b"\r\n", b"\n") != content:
            parser.exit(1, "Frozen v2 vocabulary differs. Create a new format version instead of overwriting it.\n")
    elif args.check:
        parser.exit(1, "Frozen v2 vocabulary is missing.\n")
    else:
        output.write_bytes(content)
    print("v2 vocabulary verified:", hashlib.sha256(content).hexdigest())


if __name__ == "__main__":
    main()
