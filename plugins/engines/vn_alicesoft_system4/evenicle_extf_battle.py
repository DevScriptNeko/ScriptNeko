# SPDX-License-Identifier: GPL-3.0-only
"""Bounded authoring for the 910 exact source-attributed Evenicle EXTF battle lines."""
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, replace
from hashlib import sha256
import re
from struct import pack, unpack_from
from zlib import compress, decompressobj, error as ZlibError

from scriptneko.sdk import Document, FormatError, Unit


FORMAT = "vn_alicesoft_system4:evenicle-extf-battle-speech"
CONFIG = {"variant": "evenicle-steam-extf-battle-speech-v1"}
SOURCE = "Evenicle.ex"
STOCK_SHA = "208a9cef095e7b89e70ae6d3ef8e752244315fa11a156776a883dfc9ab5d9271"
STRUCTURE_SHA = "7dea56e3d192f367237d291282be966d5f1d7bc83381cd37d81637e619ec2349"
LIMIT = 2 * 1024 * 1024
MAX_TEXT = 1024
HEADER = 32
TOP_COUNT = 288
TREE_ORDINAL = 266
MESSAGE_ROOT = "戦闘メッセージ"
SIDES = ("味方データ", "敵データ")
TEXT_LABEL = "攻撃音声_"
VOICE_LABEL = "音声番号_"
INVALID = re.compile(r"[<>@\[\]{}%$\\\x00-\x1f\x7f]")
HEADER_MAGIC = b"HEAD" + pack("<I", 12) + b"EXTF" + pack("<II", 1, TOP_COUNT) + b"DATA"


def byte_layout(value):
    count = value.bit_count()
    rotation = count if count % 2 else (-count) % 8
    return ((value << rotation) | (value >> (8 - rotation))) & 255


BYTE_LAYOUT = bytes(map(byte_layout, range(256)))
INVERSE_LAYOUT = bytes(sorted(range(256), key=BYTE_LAYOUT.__getitem__))


def decode(raw):
    if type(raw) is not bytes or not HEADER < len(raw) <= HEADER + LIMIT or raw[:24] != HEADER_MAGIC:
        raise FormatError("layout", "Expected the pinned Evenicle EXTF envelope")
    packed_size, size = unpack_from("<II", raw, 24)
    if packed_size != len(raw) - HEADER or not 0 < size <= LIMIT:
        raise FormatError("limit", "Evenicle EXTF size fields are invalid")
    stream = decompressobj()
    try:
        plain = stream.decompress(raw[HEADER:].translate(BYTE_LAYOUT), size + 1)
    except ZlibError as error:
        raise FormatError("compression", "Invalid Evenicle EXTF compressed data") from error
    if len(plain) != size or not stream.eof or stream.unconsumed_tail or stream.unused_data:
        raise FormatError("compression", "Evenicle EXTF has unexpected compression framing")
    return plain


class Reader:
    def __init__(self, raw, start=0, stop=None):
        self.raw = raw
        self.at = start
        self.stop = len(raw) if stop is None else stop

    def take(self, size):
        end = self.at + size
        if not 0 <= size <= self.stop - self.at:
            raise FormatError("layout", "An Evenicle EXTF record is truncated")
        raw = self.raw[self.at:end]
        self.at = end
        return raw

    def uint(self):
        return int.from_bytes(self.take(4), "little")

    def part(self):
        extent = self.uint()
        start = self.at
        if not 0 < extent <= self.stop - start:
            raise FormatError("layout", "An Evenicle EXTF record extent is invalid")
        self.at += extent
        return Reader(self.raw, start, self.at)

    def text(self, maximum):
        size = self.uint()
        if size % 4 or size > maximum:
            raise FormatError("layout", "An Evenicle EXTF text field exceeds its aligned bound")
        padded = self.take(size)
        raw = padded.rstrip(b"\0")
        if b"\0" in raw or size - len(raw) > 3:
            raise FormatError("layout", "An Evenicle EXTF text field has invalid padding")
        try:
            return raw.decode("cp932", "strict")
        except UnicodeError as error:
            raise FormatError("encoding", "An Evenicle EXTF field is not valid CP932") from error

    def finish(self):
        if self.at != self.stop:
            raise FormatError("layout", "An Evenicle EXTF record has trailing fields")


@dataclass(frozen=True, slots=True)
class Leaf:
    path: tuple[str, ...]
    slot: tuple[int, ...]
    value: str | int
    size_at: int
    text_at: int
    end: int
    ambiguous: bool = False


@dataclass(frozen=True, slots=True)
class Speech:
    key: str
    leaf: Leaf
    voice_id: int


@dataclass(frozen=True, slots=True)
class State:
    tree_size_at: int
    tree_end: int
    immutable_sha256: str
    rows: tuple[Speech, ...]


def tree(reader, parents=(), slot=()):
    name = reader.text(256)
    if not name or "." in name or any(not char.isprintable() for char in name):
        raise FormatError("layout", "Invalid authored Evenicle EXTF branch name")
    path = (*parents, name)
    flag = reader.uint()
    if flag == 0 and len(path) <= 4:
        children = reader.uint()
        if not 1 <= children <= 500:
            raise FormatError("limit", "Evenicle EXTF battle branches exceed their bound")
        groups = [tuple(tree(reader, path, (*slot, i))) for i in range(children)]
        names = [group[0].path[len(path)] for group in groups]
        counts = Counter(names)
        for branch_name, group in zip(names, groups, strict=True):
            yield from (replace(leaf, ambiguous=True) for leaf in group) if counts[branch_name] > 1 else group
        return
    if flag != 1 or len(path) != 5:
        raise FormatError("layout", "Expected a native Evenicle EXTF battle leaf")
    kind = reader.uint()
    size_at = reader.at
    field = reader.part()
    if field.text(256) != name or kind not in (1, 3):
        raise FormatError("layout", "Mismatched Evenicle EXTF battle leaf identity")
    text_at = field.at
    value = field.text(MAX_TEXT) if kind == 3 else field.uint()
    field.finish()
    if reader.uint() != 0:
        raise FormatError("layout", "Missing Evenicle EXTF battle leaf terminator")
    yield Leaf(path, slot, value, size_at, text_at, field.stop)


def battle_rows(plain):
    root = Reader(plain)
    for ordinal in range(TOP_COUNT):
        kind = root.uint()
        size_at = root.at
        block = root.part()
        if kind not in range(1, 7):
            raise FormatError("layout", "Unknown Evenicle EXTF top-level record kind")
        if ordinal == TREE_ORDINAL:
            if kind != 6 or block.text(256) != MESSAGE_ROOT:
                raise FormatError("layout", "Missing the exact Evenicle EXTF battle-message tree")
            found = tuple(tree(block))
            block.finish()
            bounds = size_at, root.at
    root.finish()
    voices, texts = {}, {}
    occurrences = Counter()
    for leaf in found:
        if leaf.path[0] != MESSAGE_ROOT or leaf.path[1] not in SIDES:
            raise FormatError("layout", "Unknown Evenicle EXTF battle side")
        is_text = type(leaf.value) is str
        prefix = TEXT_LABEL if is_text else VOICE_LABEL
        label = leaf.path[-1]
        if not label.startswith(prefix) or label[len(prefix):] not in tuple("012345"):
            raise FormatError("layout", "Unknown Evenicle EXTF battle leaf")
        if (is_text and INVALID.search(leaf.value)) or (not is_text and leaf.value < 1):
            raise FormatError("literal", "Invalid Evenicle EXTF battle text or voice ID")
        key = (*leaf.slot[:-1], label[-1])
        counter = is_text, key
        identity = (*key, occurrences[counter])
        occurrences[counter] += 1
        (texts if is_text else voices)[identity] = leaf
    if texts.keys() != voices.keys() or len(voices) != 1480:
        raise FormatError("layout", "Evenicle EXTF battle voice pairing differs from its pinned topology")
    rows, withheld, empty = [], 0, 0
    for identity, leaf in texts.items():
        voice = voices[identity]
        if leaf.path[:-1] != voice.path[:-1]:
            raise FormatError("layout", "An Evenicle EXTF battle voice has no matching authored branch")
        if not leaf.value:
            empty += 1
        elif leaf.ambiguous or voice.ambiguous:
            withheld += 1
        else:
            key = "battle-" + "-".join(str(part) for part in leaf.slot)
            rows.append(Speech(key, leaf, voice.value))
    if (len(rows), withheld, empty) != (910, 44, 526):
        raise FormatError("layout", "The pinned Evenicle EXTF battle speech census changed")
    return (*bounds, tuple(rows))


def protected_digest(plain, top_size_at, rows):
    # The only omitted values are the outer size word and the size/text
    # framing of the 910 editable leaves. The original field names, all
    # other bytes, and the way the retained pieces are segmented are pinned.
    digest = sha256()
    digest.update(plain[:top_size_at])
    cursor = top_size_at + 4
    for row in rows:
        leaf = row.leaf
        digest.update(pack("<I", leaf.size_at - cursor))
        digest.update(plain[cursor:leaf.size_at])
        digest.update(plain[leaf.size_at + 4:leaf.text_at])
        cursor = leaf.end
    digest.update(plain[cursor:])
    return digest.hexdigest()


def extract(raw):
    plain = decode(raw)
    start, end, rows = battle_rows(plain)
    immutables = protected_digest(plain, start, rows)
    if immutables != STRUCTURE_SHA:
        raise FormatError("layout", "Protected Evenicle EXTF topology or source metadata differs")
    units = tuple(Unit(row.key, row.leaf.value, speaker=row.leaf.path[2], order=i)
                  for i, row in enumerate(rows))
    return plain, Document(FORMAT, raw, units, State(start, end, immutables, rows))


def encode_literal(value):
    if type(value) is not str or not 0 < len(value) <= MAX_TEXT or not value.strip() or INVALID.search(value):
        raise FormatError("literal", "Enter plain Evenicle battle speech without native controls")
    try:
        raw = value.encode("cp932", "strict")
        if raw.decode("cp932", "strict") != value:
            raise UnicodeError("Noncanonical CP932 representation")
    except UnicodeError as error:
        raise FormatError("encoding", "Evenicle battle speech must be representable in CP932") from error
    if len(raw) > MAX_TEXT:
        raise FormatError("limit", "Evenicle battle speech exceeds 1024 CP932 bytes")
    return raw + bytes(-len(raw) % 4)


def pack_extf(plain):
    if not 0 < len(plain) <= LIMIT:
        raise FormatError("limit", "Evenicle EXTF exceeds its expanded size limit")
    packed = compress(plain).translate(INVERSE_LAYOUT)
    if len(packed) > LIMIT:
        raise FormatError("limit", "Evenicle EXTF exceeds its compressed size limit")
    return HEADER_MAGIC + pack("<II", len(packed), len(plain)) + packed


class EvenicleExtfBattleSpeech:
    api_version, version, format_id = 1, "1.0.0", FORMAT

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            raise FormatError("config", "Select the exact Evenicle EXTF battle speech variant")

    def parse(self, raw, config):
        self.validate_config(config)
        return extract(raw)[1]

    def render(self, document, translations, config):
        self.validate_config(config)
        if type(document) is not Document or not isinstance(translations, Mapping) or len(translations) > 910:
            raise FormatError("snapshot", "Expected the original Evenicle EXTF document and known edits")
        plain, original = extract(document.raw)
        if original != document or original.state != document.state:
            raise FormatError("snapshot", "The original Evenicle EXTF document snapshot changed")
        changes = dict(translations)
        if changes.keys() - {row.key for row in original.units}:
            raise FormatError("key", "Unknown or unresolved Evenicle EXTF battle speech key")
        state = original.state
        cursor = state.tree_size_at + 4
        chunks = []
        for row in state.rows:
            leaf = row.leaf
            revised = changes.get(row.key, leaf.value)
            if revised == leaf.value:
                continue
            value = encode_literal(revised)
            same_name = plain[leaf.size_at + 4:leaf.text_at]
            chunks.extend((plain[cursor:leaf.size_at], pack("<I", len(same_name) + 4 + len(value)),
                           same_name, pack("<I", len(value)), value))
            cursor = leaf.end
        if not chunks:
            return original.raw
        rebuilt_tree = b"".join((*chunks, plain[cursor:state.tree_end]))
        result = pack_extf(plain[:state.tree_size_at] + pack("<I", len(rebuilt_tree))
                           + rebuilt_tree + plain[state.tree_end:])
        reopened = self.parse(result, config)
        if ([(row.key, row.source, row.speaker) for row in reopened.units]
                != [(row.key, changes.get(row.key, row.source), row.speaker) for row in original.units]
                or [row.voice_id for row in reopened.state.rows] != [row.voice_id for row in state.rows]):
            raise FormatError("verification", "Edited Evenicle EXTF battle voices or speaker keys did not reopen")
        return result
