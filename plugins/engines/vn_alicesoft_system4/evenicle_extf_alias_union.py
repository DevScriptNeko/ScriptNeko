# SPDX-License-Identifier: GPL-3.0-only
"""Evenicle EXTF variant with five closed, atomic duplicate-path groups."""
from collections import Counter, defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from struct import pack

from scriptneko.sdk import Document, FormatError, Unit

from .evenicle_extf_battle import (
    MESSAGE_ROOT, Reader, Speech, battle_rows, decode, encode_literal,
    pack_extf, protected_digest, tree,
)


FORMAT = "vn_alicesoft_system4:evenicle-extf-battle-synchronized"
CONFIG = {"variant": "evenicle-steam-extf-battle-synchronized-v1"}
MASKED = "df44c8499c79e04510ea01ce697dfe75ded488b64f516ffbb392d5ab6e58cc7f"
PAIRS = (
    ((1, 14, 8, 0), (1, 14, 9, 0)),
    ((1, 55, 5, 0), (1, 61, 5, 0)),
    ((1, 72, 4, 0), (1, 90, 4, 0)),
    ((1, 171, 3, 0), (1, 178, 3, 0)),
    ((1, 171, 4, 0), (1, 178, 4, 0)),
)


@dataclass(frozen=True)
class Snapshot:
    start: int
    end: int
    rows: tuple[Speech, ...]
    aliases: tuple[tuple[Speech, Speech], ...]


def linked_pairs(plain, start, end):
    reader = Reader(plain, start + 4, end)
    if reader.text(256) != MESSAGE_ROOT:
        raise FormatError("layout", "Missing the original Evenicle battle-message tree")
    leaves = tuple(tree(reader))
    reader.finish()
    branches = defaultdict(list)
    voices = {}
    occurrences = Counter()
    for leaf in leaves:
        is_text = type(leaf.value) is str
        relation = (*leaf.slot[:-1], leaf.path[-1][-1])
        discriminator = (is_text, relation)
        identity = (*relation, occurrences[discriminator])
        occurrences[discriminator] += 1
        if is_text:
            branches[leaf.path].append((leaf, identity))
        else:
            voices[identity] = leaf
    qualified = {}
    for family in branches.values():
        if len(family) != 2:
            continue
        pairs = tuple((leaf, voices[identity]) for leaf, identity in family)
        slots = tuple(leaf.slot for leaf, _ in pairs)
        if slots not in PAIRS:
            continue
        if (not all(leaf.ambiguous and voice.ambiguous and leaf.value for leaf, voice in pairs)
                or len({(leaf.value, voice.value) for leaf, voice in pairs}) != 1):
            raise FormatError("snapshot", "The two copies of an Evenicle battle alias disagree")
        key = "battle-alias-" + "-".join(map(str, slots[0]))
        qualified[slots] = tuple(Speech(key, leaf, voice.value) for leaf, voice in pairs)
    if set(qualified) != set(PAIRS):
        raise FormatError("layout", "The exact Evenicle duplicate-path groups are missing")
    return tuple(qualified[slots] for slots in PAIRS)


def immutable(plain, state):
    physical = sorted((*state.rows, *(leaf for pair in state.aliases for leaf in pair)),
                      key=lambda row: row.leaf.size_at)
    return protected_digest(plain, state.start, physical)


def extract(raw):
    plain = decode(raw)
    start, end, rows = battle_rows(plain)
    aliases = linked_pairs(plain, start, end)
    state = Snapshot(start, end, rows, aliases)
    if immutable(plain, state) != MASKED:
        raise FormatError("snapshot", "The Evenicle original text tree metadata changed")
    logical = (*rows, *(first for first, _ in aliases))
    units = tuple(Unit(row.key, row.leaf.value, speaker=row.leaf.path[2], order=i)
                  for i, row in enumerate(logical))
    return plain, Document(FORMAT, raw, units, state)


class EvenicleSynchronizedBattleSpeech:
    api_version, version, format_id = 1, "1.0.0", FORMAT

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            raise FormatError("config", "Select the synchronized Evenicle battle speech variant")

    def parse(self, raw, config):
        self.validate_config(config)
        return extract(raw)[1]

    def render(self, document, translations, config):
        self.validate_config(config)
        if type(document) is not Document or not isinstance(translations, Mapping) or len(translations) > 915:
            raise FormatError("snapshot", "Expected the original Evenicle battle document and known replacements")
        plain, original = extract(document.raw)
        if original != document or original.state != document.state:
            raise FormatError("snapshot", "The original Evenicle battle snapshot changed")
        changes = dict(translations)
        if changes.keys() - {unit.key for unit in original.units}:
            raise FormatError("key", "An Evenicle duplicate-path key is not editable")
        state = original.state
        physical = sorted((*state.rows, *(item for pair in state.aliases for item in pair)),
                          key=lambda row: row.leaf.size_at)
        cursor = state.start + 4
        chunks = []
        for row in physical:
            leaf = row.leaf
            revised = changes.get(row.key, leaf.value)
            if revised == leaf.value:
                continue
            value = encode_literal(revised)
            name = plain[leaf.size_at + 4:leaf.text_at]
            chunks.extend((plain[cursor:leaf.size_at], pack("<I", len(name) + 4 + len(value)), name,
                           pack("<I", len(value)), value))
            cursor = leaf.end
        if not chunks:
            return original.raw
        subtree = b"".join((*chunks, plain[cursor:state.end]))
        rebuilt = pack_extf(plain[:state.start] + pack("<I", len(subtree)) + subtree + plain[state.end:])
        fresh = self.parse(rebuilt, config)
        if [(unit.key, unit.source, unit.speaker) for unit in fresh.units] != [
                (unit.key, changes.get(unit.key, unit.source), unit.speaker) for unit in original.units]:
            raise FormatError("verification", "Evenicle synchronized text changed its stable source identity")
        return rebuilt
