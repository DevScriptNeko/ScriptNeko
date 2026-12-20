# SPDX-License-Identifier: GPL-3.0-only
"""Joint AIN/EXTF projection of the installed Evenicle battle cast."""
from collections.abc import Mapping
from dataclasses import dataclass, replace
from hashlib import sha256
import json
from struct import pack, unpack_from

from scriptneko.sdk import ArchiveIndex, ArchiveMember, Document, FormatError, GameAssetError, NativePackageContext

from .afa2 import aliases, read, size, write
from .ain6 import Ain6Messages, LIMIT as AIN_LIMIT, plain
from .ain_speakers import strings_at
from .evenicle_extf_battle import LIMIT as EXTF_LIMIT, SOURCE as EXTF
from .evenicle_extf_alias_union import CONFIG as RAW_CONFIG, EvenicleSynchronizedBattleSpeech as EvenicleExtfBattleSpeech


AIN = "Evenicle.ain"
FORMAT = 'vn_alicesoft_system4:evenicle-extf-native-english-actors-synchronized'
PACKAGE = 'vn_alicesoft_system4:evenicle-ain-extf-battle-actors-synchronized'
CONFIG = {"variant": 'evenicle-exact-en-ain-extf-actor-projection-synchronized-v1'}
MAGIC = b"SN-EVENICLE-ACTOR\x00\x02"
MAX_NAMES = 16 * 1024
MAPPING_SHA = "7678e254d5bb27918020523d18b3997629ba549973955cc10935ec727a17a6bb"
AIN_CONFIG = {
    "variant": "ai2-v6-msg1-exact-speaker-calls-v1",
    "message_offset": 8742052,
    "prefix_sha256": "075e009a7113d1f1975719b5b0a2dc37f54a7b682aab65b500113a96239ae9e4",
    "tail_sha256": "7d33cf09d2301079f2f67b5aaec40e707e62da6a0dd1a719ba80bb8ad55a584c",
    "speaker_functions": (7097, 7100, 7102, 7105),
    "voice_function": 4286,
    "string_offset": 95107,
    "switch_offset": 61003,
}
# Only native STR0 index pairs are stored here. The labels are derived locally.
ACTOR_INDEX_PAIRS = (
    (1278, 30704), (1281, 30770), (1284, 30771), (1286, 30773), (1289, 34045), (1290, 6349), (1292,
    30799), (1295, 30797), (1296, 30784), (1388, 34052), (1391, 34053), (1394, 34054), (1397,
    34055), (1400, 34056), (1403, 34057), (1406, 34058), (1409, 34059), (1412, 34060), (1415,
    34061), (1418, 34062), (1421, 34063), (1424, 34064), (1427, 34065), (1430, 34066), (1782,
    34068), (1784, 34069), (1785, 34070), (1786, 34071), (1787, 34072), (1788, 34073), (1789,
    34074), (1790, 34075), (1791, 34076), (2767, 34157), (2777, 7501), (2778, 34137), (2779, 30852),
    (2829, 30838), (2831, 30809), (2865, 34139), (2913, 34142), (3043, 34146), (3229, 34153), (3297,
    34158), (3306, 30828), (3658, 34194), (3808, 34210), (3815, 34211), (3817, 34213), (3819,
    34215), (3845, 34226), (3851, 34227), (4357, 34432), (4361, 30802), (5632, 34441), (5641,
    34442), (6789, 34503), (6790, 34504), (6791, 34505), (6792, 34506), (6793, 34507), (6794,
    34508), (6795, 34509), (6796, 34510), (6797, 30921), (6798, 34511), (6799, 34512), (6801,
    34513), (6802, 34514), (6803, 34515), (6805, 34516), (6925, 34519), (6926, 34520), (7071,
    34524), (7076, 34528), (7078, 34529), (7080, 34530), (7084, 34533), (7085, 34534), (7090,
    34536), (7093, 34537), (7097, 34539), (7099, 34540), (7102, 34542), (7109, 34545), (7115,
    34548), (7117, 34549), (7122, 34552), (7124, 34553), (7128, 7511), (7131, 34555), (7134, 34557),
    (7141, 30758), (7148, 34565), (7151, 34567), (7154, 34569), (7156, 34570), (7164, 34576), (7166,
    34578), (7169, 34580), (7172, 34581), (7174, 34582), (7183, 30947), (7185, 34584), (7187,
    34585), (7191, 34587), (7194, 34588), (7197, 34590), (7200, 34591), (7203, 34593), (7205,
    30829), (7212, 34598), (7215, 34599), (7218, 34600), (7226, 34602), (7228, 34603), (7233,
    34606), (7235, 34607), (7237, 34608), (7239, 34609), (7241, 34610), (7243, 34611), (7245,
    34612), (7247, 34613), (7249, 34614), (7251, 34615), (7253, 34616), (7255, 34617), (7259,
    34619), (7262, 34621), (7264, 34622), (7266, 31585), (7268, 34623), (7270, 31586), (7271,
    34624), (7273, 31832), (7275, 34625), (7280, 34628), (7290, 34632), (7293, 34634), (7295,
    34635), (7298, 34637), (7301, 34638), (7306, 34641), (7309, 34643), (7312, 34644), (7317,
    34647), (7321, 34650), (7323, 34651), (7326, 34653), (7329, 34655), (7331, 34656), (7342,
    34660), (7345, 34662), (7348, 34664), (7350, 34665), (7353, 3765), (7356, 34668), (7358, 34669),
    (7365, 34672), (7367, 34673), (7369, 34674), (7371, 34675), (7374, 34676), (7376, 34677), (7378,
    34678), (7382, 34679), (7384, 34680), (7388, 34681), (7391, 34682), (7394, 34684), (7396,
    34685), (7398, 34686), (7403, 34689), (7405, 34690), (7407, 30780), (7409, 34691), (7411,
    34693), (7414, 30806), (7417, 34696), (7421, 30818), (7424, 34700), (7432, 34706), (7435,
    34708), (7439, 34709), (7442, 34710), (7445, 34711), (7448, 34712), (7454, 34713), (7457,
    34715), (7460, 34717), (7462, 34718), (7464, 34719), (7484, 34722), (7488, 34724),
)


def valid_config(config):
    if not isinstance(config, Mapping) or dict(config) != CONFIG:
        raise FormatError("config", "Select the exact Evenicle AIN and EXTF actor projection")


def names_from_ain(raw):
    body = plain(raw)
    start = AIN_CONFIG["message_offset"]
    prefix = body[:start + 12]
    if (len(prefix) != start + 12 or sha256(prefix).hexdigest() != AIN_CONFIG["prefix_sha256"]
            or unpack_from("<I", prefix, start + 4)[0] != 65475):
        raise FormatError("snapshot", "The Evenicle AIN instruction prefix differs from the registered edition")
    cursor = start + 12
    for _ in range(65475):
        if cursor > len(body) - 4:
            raise FormatError("layout", "An Evenicle AIN message bound is invalid")
        count, = unpack_from("<I", body, cursor)
        if count > 65536 or cursor + 4 + count > len(body):
            raise FormatError("layout", "An Evenicle AIN message bound is invalid")
        cursor += 4 + count
    tail = body[cursor:]
    if sha256(tail).hexdigest() != AIN_CONFIG["tail_sha256"]:
        raise FormatError("snapshot", "Evenicle AIN lookup values or protected sections changed")
    strings = strings_at(tail, AIN_CONFIG["string_offset"])
    names = {strings[key].decode("cp932"): strings[value].decode("ascii") for key, value in ACTOR_INDEX_PAIRS}
    require_names(names)
    return names


def require_names(names):
    if (type(names) is not dict or len(names) != 195 or len(set(names.values())) != 195
            or any(type(key) is not str or not 1 <= len(key) <= 128 or type(value) is not str
                   or not value.isascii() or not value.strip() or len(value) > 128
                   or not value.isprintable() for key, value in names.items())):
        raise FormatError("layout", "The Evenicle native actor identity map differs from its source")
    try:
        encoded = sorted((source.encode("cp932").hex(), display.encode("ascii").hex())
                         for source, display in names.items())
    except UnicodeError as error:
        raise FormatError("encoding", "The Evenicle native actor map has invalid encoding") from error
    serial = json.dumps(encoded, separators=(",", ":")).encode("ascii")
    if sha256(serial).hexdigest() != MAPPING_SHA:
        raise FormatError("snapshot", "The Evenicle original actor lookup map changed")


def encode_names(names):
    require_names(names)
    raw = json.dumps(names, sort_keys=True, separators=(",", ":")).encode("ascii")
    if not 0 < len(raw) <= MAX_NAMES:
        raise FormatError("limit", "The Evenicle actor header exceeds its size limit")
    return MAGIC + pack("<I", len(raw)) + raw


def projection(raw):
    at = len(MAGIC)
    if type(raw) is not bytes or len(raw) <= at + 4 or not raw.startswith(MAGIC):
        raise FormatError("variant", "Expected the exact generated Evenicle battle actor document")
    width, = unpack_from("<I", raw, at)
    end = at + 4 + width
    if not 0 < width <= MAX_NAMES or end >= len(raw) or len(raw) - end > EXTF_LIMIT + 32:
        raise FormatError("limit", "The Evenicle battle actor projection exceeds its bounds")
    try:
        names = json.loads(raw[at + 4:end].decode("ascii"))
    except (UnicodeError, ValueError, RecursionError) as error:
        raise FormatError("layout", "The Evenicle actor header is malformed") from error
    if encode_names(names) != raw[:end]:
        raise FormatError("snapshot", "The source-derived Evenicle actor header changed")
    return names, raw[:end], raw[end:]


class EvenicleBattleActorText:
    api_version, version, format_id = 1, "1.0.0", FORMAT

    def __init__(self):
        self.original = EvenicleExtfBattleSpeech()

    def validate_config(self, config):
        valid_config(config)

    def parse(self, raw, config):
        valid_config(config)
        names, _, native = projection(raw)
        origin = self.original.parse(native, RAW_CONFIG)
        if set(names) != {unit.speaker for unit in origin.units}:
            raise FormatError("snapshot", "An Evenicle battle actor has no exact native display name")
        units = tuple(replace(unit, speaker=names[unit.speaker]) for unit in origin.units)
        # The original source speaker branch and voice ID remain in native state.
        return Document(self.format_id, raw, units, origin.state)

    def render(self, document, translations, config):
        valid_config(config)
        if type(document) is not Document:
            raise FormatError("snapshot", "Expected the original Evenicle battle projection")
        fresh = self.parse(document.raw, config)
        if fresh != document or fresh.state != document.state:
            raise FormatError("snapshot", "The original Evenicle battle actor view changed")
        _, metadata, native = projection(fresh.raw)
        rebuilt = self.original.render(self.original.parse(native, RAW_CONFIG), translations, RAW_CONFIG)
        updated = metadata + rebuilt
        if tuple((unit.key, unit.speaker) for unit in self.parse(updated, config).units) != tuple(
                (unit.key, unit.speaker) for unit in fresh.units):
            raise FormatError("verification", "An Evenicle source actor changed in the edited view")
        return updated


@dataclass(frozen=True)
class Snapshot:
    digests: tuple[str, ...]
    metadata: bytes
    locales: tuple[str, str]


def bounded(stream, limit):
    length = size(stream)
    if not 0 < length <= limit:
        raise GameAssetError("limit", "An Evenicle native source exceeds its bounded byte size")
    return read(stream, 0, length)


def equivalent_text(plugin, original, candidate, config):
    old = plugin.parse(original, config)
    new = plugin.parse(candidate, config)
    if [(row.key, row.speaker) for row in old.units] != [(row.key, row.speaker) for row in new.units]:
        raise GameAssetError("metadata", "An Evenicle replacement changed its stable key or source actor")
    changed = {before.key: after.source for before, after in zip(old.units, new.units, strict=True)
               if before.source != after.source}
    if plugin.render(old, changed, config) != candidate:
        raise GameAssetError("metadata", "An Evenicle replacement altered uneditable fields or noncanonical bytes")


class EvenicleBattleActors:
    api_version, version, codec_id, can_write = 2, "1.0.0", PACKAGE, True

    def validate_config(self, config):
        try:
            valid_config(config)
        except FormatError as error:
            raise GameAssetError("config", str(error)) from error

    def validate_context(self, config, *, context):
        self.validate_config(config)
        if type(context) is not NativePackageContext:
            raise GameAssetError("context", "Expected the Evenicle source edition and requested locales")

    def inputs(self, sources, config, context):
        self.validate_context(config, context=context)
        if set(sources) != {AIN, EXTF}:
            raise GameAssetError("sources", "Use the original Evenicle AIN and EXTF exactly once")
        ain, extf = bounded(sources[AIN], AIN_LIMIT), bounded(sources[EXTF], EXTF_LIMIT + 32)
        try:
            metadata = encode_names(names_from_ain(ain))
            EvenicleBattleActorText().parse(metadata + extf, CONFIG)
        except FormatError as error:
            raise GameAssetError("variant", str(error)) from error
        snapshot = Snapshot(tuple(sha256(raw).hexdigest() for raw in (ain, extf)), metadata,
                            (context.source_locale, context.target_locale))
        members = (ArchiveMember(AIN, AIN, len(ain)), ArchiveMember(EXTF, EXTF, len(metadata) + len(extf)))
        return ArchiveIndex(self.codec_id, members, snapshot), {AIN: ain, EXTF: extf}

    def inspect(self, sources, config, *, context):
        return self.inputs(sources, config, context)[0]

    def stable(self, sources, index, config, context):
        fresh, blobs = self.inputs(sources, config, context)
        if type(index) is not ArchiveIndex or index != fresh or index.state != fresh.state:
            raise GameAssetError("index", "The Evenicle source package or project context changed")
        return fresh, blobs

    def read_member(self, sources, index, key, output, config, *, context):
        current, blobs = self.stable(sources, index, config, context)
        current.member(key)
        if size(output) or any(aliases(output, source) for source in sources.values()):
            raise GameAssetError("streams", "Use an empty independent Evenicle output stream")
        write(output, current.state.metadata + blobs[key] if key == EXTF else blobs[key])

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        current, blobs = self.stable(sources, index, config, context)
        if set(outputs) != {AIN, EXTF} or not isinstance(replacements, Mapping) or set(replacements) - {AIN, EXTF}:
            raise GameAssetError("mapping", "Expected outputs for both Evenicle original sources")
        streams = [*sources.values(), *outputs.values(), *replacements.values()]
        if any(size(output) for output in outputs.values()) or any(
                aliases(first, second) for i, first in enumerate(streams) for second in streams[i + 1:]):
            raise GameAssetError("streams", "Use disjoint inputs and empty independent Evenicle outputs")
        for key, stream in replacements.items():
            if key == AIN:
                candidate = bounded(stream, AIN_LIMIT)
                try:
                    equivalent_text(Ain6Messages(), blobs[AIN], candidate, AIN_CONFIG)
                    if encode_names(names_from_ain(candidate)) != current.state.metadata:
                        raise GameAssetError("metadata", "An Evenicle AIN actor string changed")
                except FormatError as error:
                    raise GameAssetError("metadata", str(error)) from error
                blobs[AIN] = candidate
            else:
                candidate = bounded(stream, len(MAGIC) + 4 + MAX_NAMES + EXTF_LIMIT + 32)
                try:
                    _, metadata, raw = projection(candidate)
                    if metadata != current.state.metadata:
                        raise GameAssetError("metadata", "An Evenicle EXTF actor header changed")
                    equivalent_text(EvenicleBattleActorText(), metadata + blobs[EXTF], candidate, CONFIG)
                except FormatError as error:
                    raise GameAssetError("metadata", str(error)) from error
                blobs[EXTF] = raw
        self.stable(sources, index, config, context)
        for key, output in outputs.items():
            write(output, blobs[key])
