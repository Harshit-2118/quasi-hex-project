"""Reversible v1 phrase addresses for the Quasi-Hex grid."""

import math

# This order is part of the address format. The nouns come from quirky_bases.txt.
NOUNS = tuple("""
acorn avocado badger bagel bagpipe bamboo bandana banjo bassoon beagle beaver bee
beetle biscuit bison blimp blob bobcat bonfire bonsai boulder bramble bubble bucket
bugle burrow butter buzzard cabbage cacao cactus camel canary candle canoe canyon
carrot cashew castle catnip cedar cello cheddar cherry chimney chipmunk chowder clam
clover cobweb cocoa coconut comet compass conch coral coyote crab crane crayon cricket
crumb crystal custard dahlia daisy deer dingo dolphin domino donut dragon drum dryad
dune eagle echidna eclair eel egret elf elk ember emerald fable falcon fawn feather
fedora fennec fern fiddle finch firefly fjord flapjack flute fondue forest fossil fox
fudge gadget gazebo gecko geode geyser ginger giraffe glacier gnome goblin gondola
goose gopher gourd gremlin griffin grotto gull gumbo halibut halo hammock harp hazel
hedgehog heron hive honey hornet hound hyena iceberg igloo iguana imp impala iris
jackal jaguar jamboree jelly jester jigsaw jukebox kale kangaroo kayak kelp kestrel
kettle kite kitten kiwi koala koi kombucha kumquat lagoon lantern lark latte lava
lavender lemon lemur lentil leopard lichen lilac lily lion lizard llama lobster
locust loon lotus lynx macaw magenta magnet magnolia mallard mammoth mango maple
marble marigold marmot marsh meadow melon meteor minnow mint mirage miso mist
monsoon moon moose moped mosaic moss moth muffin mule mustard nebula nectar
newt nimbus nomad noodle nugget nutmeg oak oasis oboe ocean ocelot octopus ogre
olive onyx opal orbit orchid origami osprey ostrich otter owl oyster paddle pancake
panda panther papaya parasol pasta peach peacock pear pearl pebble pelican penguin
petal phantom phoenix piano pickle picnic pine planet plum pollen poppy portal
possum potato prairie pretzel prism pudding puffin puma pumpkin puppet puzzle quail
quartz quasar quill quilt rabbit raccoon radar radish rainbow raisin rascal raven
ravioli reef relic rhubarb ribbon robin rocket rooster rumba saffron salmon salsa
samba sapphire scone seagull seal shark shrimp shuttle skiff skillet sled sleigh
snail snorkel sparrow spatula sphinx spider squid stork storm sundial sunrise swan
syrup tabby taffy tango tapir teapot thimble thistle thunder tinsel toffee tofu
tomato topaz tortilla tortoise trellis truffle trumpet tulip turnip tuxedo typhoon
unicorn urchin vanilla velvet violet vortex vulture waffle wagon walnut walrus
warlock wasabi weasel whale whistle widget willow windmill wizard wolf wombat
wren zebra zephyr zeppelin zipper zodiac zombie zucchini
""".split())

DESCRIPTORS = tuple("""
applauding balancing blinking bouncing breakdancing bumbling cartwheeling dancing drawing
dazzling doodling dreaming drifting fidgeting fishing flipping floating flying
frolicking galloping giggling glittering gliding grinning humming jumping juggling
laughing limping marching moonwalking mumbling napping noodling orbiting
paddling painting pirouetting plotting prancing racing rambling resting roaming
rolling rowing rumbling sailing scheming singing skipping sleeping sliding smiling
snoring sparkling spinning sprinting strolling sunbathing surfing swaying tiptoeing
twinkling tumbling wandering whirling whistling winking wobbling zigzagging
""".split())

ADVERBS = tuple("""
boldly briskly brightly calmly cheerfully cleverly daily eagerly faintly fiercely
gently gladly grandly happily hastily jauntily lazily loudly merrily neatly nimbly
proudly quickly quietly rarely rapidly secretly serenely shyly silently sleepily
slowly softly solemnly steadily sweetly swiftly warmly wistfully wildly
""".split())

_NOUN_INDEX = {word: i for i, word in enumerate(NOUNS)}
_DESCRIPTOR_INDEX = {word: i for i, word in enumerate(DESCRIPTORS)}
_ADVERB_INDEX = {word: i for i, word in enumerate(ADVERBS)}
_PAIR_COUNT = len(NOUNS) * len(DESCRIPTORS)
_LONG_COUNT = _PAIR_COUNT * len(ADVERBS)
_PAIR_STRIDE = 997
_PAIR_INVERSE = pow(_PAIR_STRIDE, -1, _PAIR_COUNT)

DEFAULT_CELL_COUNT = 6_800_861_874_583
DEFAULT_RADICES = (161, 135_301, 312_203)
PHRASE_VERSION = "v1"


class PhraseNames:
    """Encode the default grid as the full Cartesian product of three phrase banks."""

    def __init__(self, total_cells: int):
        self.total_cells = total_cells
        if total_cells == DEFAULT_CELL_COUNT:
            self.radices = DEFAULT_RADICES
        else:
            # Use a contiguous range for custom grids, which can have prime cell counts.
            width = max(1, round(total_cells ** (1 / 3)))
            while width ** 3 < total_cells:
                width += 1
            self.radices = (width, width, width)
        self.multiplier = 1_000_003
        while math.gcd(self.multiplier, total_cells) != 1:
            self.multiplier += 2
        self.inverse = pow(self.multiplier, -1, total_cells)

    def _check_capacity(self):
        first, second, third = self.radices
        if first > _PAIR_COUNT or max(second, third) > _LONG_COUNT:
            raise ValueError("custom grid exceeds the capacity of the phrase word bank")

    @staticmethod
    def _format(digit: int, short: bool) -> str:
        pair, prefix = (digit, 0) if short else divmod(digit, len(ADVERBS))
        pair = pair * _PAIR_STRIDE % _PAIR_COUNT
        noun, descriptor = divmod(pair, len(DESCRIPTORS))
        words = f"{DESCRIPTORS[descriptor]} {NOUNS[noun]}"
        return words if short else f"{ADVERBS[prefix]} {words}"

    @staticmethod
    def _parse(phrase: str, short: bool) -> int:
        words = phrase.lower().split()
        if len(words) != (2 if short else 3):
            raise ValueError("expected three slash-separated phrases with 2, 3 and 3 words")
        try:
            prefix = 0 if short else _ADVERB_INDEX[words[0]]
            pair = _NOUN_INDEX[words[-1]] * len(DESCRIPTORS) + _DESCRIPTOR_INDEX[words[-2]]
        except KeyError as exc:
            raise ValueError(f"unknown phrase word: {exc.args[0]}") from exc
        pair = pair * _PAIR_INVERSE % _PAIR_COUNT
        return pair if short else pair * len(ADVERBS) + prefix

    def encode(self, index: int) -> str:
        self._check_capacity()
        if not 0 <= index < self.total_cells:
            raise ValueError(f"Cell index {index} out of range.")
        _, middle_base, last_base = self.radices
        prefix, last = divmod(index * self.multiplier % self.total_cells, last_base)
        first, middle = divmod(prefix, middle_base)
        return " / ".join((self._format(first, True), self._format(middle, False),
                           self._format(last, False)))

    def decode(self, address: str) -> int:
        self._check_capacity()
        phrases = address.strip().split("/")
        if len(phrases) != 3:
            raise ValueError("expected three slash-separated phrases")
        encoded = 0
        for position, (phrase, radix) in enumerate(zip(phrases, self.radices, strict=True)):
            digit = self._parse(phrase, position == 0)
            if digit >= radix:
                raise ValueError("phrase is outside the word bank for this position")
            encoded = encoded * radix + digit
        if encoded >= self.total_cells:
            raise ValueError("phrase address is outside the configured grid")
        return encoded * self.inverse % self.total_cells
