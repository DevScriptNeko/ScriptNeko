# SPDX-License-Identifier: GPL-3.0-only
"""Physical battle variants, including distinct repeated branches. No winner assumption."""
from collections.abc import Mapping
from hashlib import sha256
import re
from struct import pack

from plugins.vn_alicesoft_system4 import evenicle_extf_alias_union as tree
from plugins.vn_alicesoft_system4 import evenicle_extf_battle as ex
from plugins.vn_alicesoft_system4 import evenicle_battle_actors_union as pair
from plugins.vn_alicesoft_system4.afa2 import aliases, size, write
import json
from scriptneko.sdk import ArchiveIndex, ArchiveMember, Document, FormatError, GameAssetError, Unit
from .actors import ScriptActors, battle_header, OPTIONS
from .carrier import GuardedEveniclePackage

FORMAT = 'resource_evenicle_msg1_percent:battle-physical-roles'
PACKAGE = 'resource_evenicle_msg1_percent:paired-all-branches'

TOKEN = re.compile(r'\[<@[^@<>\[\]\x00-\x20]+@>\]|<@[^@<>\[\]\x00-\x20]+@>')
PIN = '441fb6183e9a8f3d0a84b453fb6ca50a84ed33e14e35377f60097f202dafe468'
AIN, EXTF = pair.AIN, pair.EXTF


def encoded(value):
    if (type(value) is not str or not 1 <= len(value) <= ex.MAX_TEXT
            or not TOKEN.sub('', value).strip() or ex.INVALID.search(TOKEN.sub('', value))):
        raise FormatError('literal', 'Enter plain text around the existing log placeholders')
    try:
        raw = value.encode('cp932')
        if len(raw) > ex.MAX_TEXT or raw.decode('cp932') != value:
            raise UnicodeError
    except UnicodeError as error:
        raise FormatError('encoding', 'Use at most 1024 round-trippable CP932 bytes') from error
    return raw + bytes(-len(raw) % 4)


def rewrite(plain, spans):
    output = bytearray()
    cursor = 0
    for start, at, end, value in spans:
        header = plain[start+4:at]
        output.extend(plain[cursor:start])
        output.extend(pack('<I', len(header) + 4 + len(value)))
        output.extend(header)
        output.extend(pack('<I', len(value)))
        output.extend(value)
        cursor = end
    return bytes(output) + plain[cursor:]


def decode(native):
    plain = ex.decode(native)
    start, end, rows = ex.battle_rows(plain)
    aliases = tree.linked_pairs(plain, start, end)
    existing = {r.leaf.slot for r in rows} | {r.leaf.slot for group in aliases for r in group}
    data = ex.Reader(plain, start + 4, end)
    if data.text(256) != ex.MESSAGE_ROOT:
        raise FormatError('layout', 'Missing battle speech tree')
    leaves = tuple(ex.tree(data))
    data.finish()
    variant = []
    for line, voice in zip(leaves[::2], leaves[1::2], strict=True):
        if (type(line.value) is not str or type(voice.value) is not int
                or line.slot[:-1] != voice.slot[:-1] or line.slot[-1]+1 != voice.slot[-1]
                or line.path[:-1] != voice.path[:-1] or line.path[-1][-1] != voice.path[-1][-1]):
            raise FormatError('layout', 'The stored text and voice no longer form adjacent siblings')
        if line.value and line.slot not in existing:
            if not line.ambiguous or not voice.ambiguous:
                raise FormatError('layout', 'Expected a repeated branch')
            key = 'battle-slot-' + '-'.join(map(str, line.slot))
            variant.append(ex.Speech(key, line, voice.value))
    if len(variant) != 34:
        raise FormatError('layout', 'Unexpected physical speech count')
    state = tree.Snapshot(start, end, rows + tuple(variant), aliases)
    blocks = ex.Reader(plain, end)
    fields, mask = {}, []
    for index in range(267, 284):
        if blocks.uint() != 3:
            raise FormatError('layout', 'Expected battle log string')
        pos = blocks.at
        field = blocks.part()
        field.text(256)
        at = field.at
        value = field.text(ex.MAX_TEXT)
        field.finish()
        if plain[at+4:field.stop] != encoded(value):
            raise FormatError('encoding', 'Noncanonical battle log padding')
        fields['battle-log-' + str(index)] = (pos, at, field.stop, value)
        controls = TOKEN.findall(value)
        masked = b''.join(pack('<H', len(t.encode('cp932'))) + t.encode('cp932') for t in controls)
        mask.append((pos, at, field.stop, masked))
    if tree.immutable(rewrite(plain, mask), state) != PIN:
        raise FormatError('snapshot', 'Battle log parameters or protected game data changed')
    return plain, state, fields


class BattleLog:
    @staticmethod
    def projection(raw):
        if (type(raw) is not bytes or not 10197 < len(raw) <= 10197 + pair.EXTF_LIMIT + 32
                or sha256(raw[:10197]).hexdigest() != 'efcf0b6460940fb71d96df6fcaf583e1992bfbfb3bd1323f89fa7764bee5b86e'):
            raise FormatError('metadata', 'Unexpected actor metadata')
        return json.loads(raw[:10197]), raw[:10197], raw[10197:]

    api_version, version, format_id = 1, '1.0.0', FORMAT

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != OPTIONS:
            raise FormatError('config', 'Select the exact Steam battle log recipe')

    def parse(self, raw, config):
        self.validate_config(config)
        names, _, native = self.projection(raw)
        _, state, fields = decode(native)
        speech = (*state.rows[:910], *(a for a, _ in state.aliases), *state.rows[910:])
        if {s.leaf.path[2] for s in speech} != set(names):
            raise FormatError('layout', 'Unknown actor in battle speech')
        units = [Unit(s.key, s.leaf.value, speaker=names[s.leaf.path[2]], order=i)
                 for i, s in enumerate(speech)]
        for key, (_, _, _, text) in fields.items():
            units.append(Unit(key, text, order=len(units)))
        return Document(FORMAT, raw, tuple(units), state)

    def render(self, document, translations, config):
        if type(document) is not Document or not isinstance(translations, Mapping) or len(translations) > 966:
            raise FormatError('snapshot', 'Use the original battle log and speech document')
        doc = self.parse(document.raw, config)
        if doc != document or doc.state != document.state:
            raise FormatError('snapshot', 'Battle log source has changed')
        edits = dict(translations)
        if edits.keys() - {u.key for u in doc.units}:
            raise FormatError('key', 'Unknown battle entry')
        _, metadata, native = self.projection(doc.raw)
        raw, state, fields = decode(native)
        logs, lines = [], []
        for key, (pos, at, end, before) in fields.items():
            value = edits.get(key, before)
            if value != before:
                payload = encoded(value)
                if TOKEN.findall(before) != TOKEN.findall(value):
                    raise FormatError('controls', 'Keep each placeholder and its brackets in the same order')
                logs.append((pos, at, end, payload))
        physical = (*state.rows, *(s for pair_rows in state.aliases for s in pair_rows))
        for s in sorted(physical, key=lambda x: x.leaf.size_at):
            leaf = s.leaf
            value = edits.get(s.key, leaf.value)
            if value != leaf.value:
                lines.append((leaf.size_at, leaf.text_at, leaf.end, ex.encode_literal(value)))
        if not logs and not lines:
            return document.raw
        rebuilt = rewrite(raw, lines + logs)
        delta = sum(len(payload) + at + 4 - end for _, at, end, payload in lines)
        size = state.end - state.start - 4 + delta
        rebuilt = rebuilt[:state.start] + pack('<I', size) + rebuilt[state.start+4:]
        result = metadata + ex.pack_extf(rebuilt)
        fresh = self.parse(result, config)
        if [(u.key,u.speaker,u.source) for u in fresh.units] != [
                (u.key,u.speaker,edits.get(u.key,u.source)) for u in doc.units]:
            raise FormatError('verification', 'Edited battle log or actor did not reopen')
        return result


class BattleLogPackage(GuardedEveniclePackage):
    codec_id = PACKAGE

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != OPTIONS:
            raise GameAssetError('config', 'Select the exact paired battle log recipe')

    def inputs(self, sources, config, context):
        self.validate_context(config, context=context)
        if set(sources) != {AIN, EXTF}:
            raise GameAssetError('sources', 'Expected both native Evenicle files')
        data = pair.bounded(sources[AIN], pair.AIN_LIMIT)
        ext = pair.bounded(sources[EXTF], pair.EXTF_LIMIT + 32)
        try:
            metadata = battle_header(data)
            BattleLog().parse(metadata + ext, OPTIONS)
        except FormatError as error:
            raise GameAssetError('metadata', str(error)) from error
        state = pair.Snapshot(tuple(sha256(b).hexdigest() for b in (data,ext)), metadata,
                              (context.source_locale, context.target_locale))
        members = (ArchiveMember(AIN, AIN, len(data)), ArchiveMember(EXTF, EXTF, len(metadata) + len(ext)))
        return ArchiveIndex(PACKAGE, members, state), {AIN:data, EXTF:ext}

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        current, blobs = self.stable(sources, index, config, context)
        if not isinstance(replacements, Mapping) or set(replacements)-{AIN,EXTF} or set(outputs)!={AIN,EXTF}:
            raise GameAssetError('mapping', 'Expected the original battle text pair')
        streams = [*sources.values(), *outputs.values(), *replacements.values()]
        if any(size(out) for out in outputs.values()) or any(
                aliases(a,b) for i,a in enumerate(streams) for b in streams[i+1:]):
            raise GameAssetError('streams', 'Use independent streams and empty outputs')
        metadata = current.state.metadata
        try:
            if AIN in replacements:
                data = pair.bounded(replacements[AIN], pair.AIN_LIMIT)
                pair.equivalent_text(ScriptActors(), blobs[AIN], data, OPTIONS)
                if battle_header(data) != metadata:
                    raise FormatError('metadata', 'Actor table changed')
                blobs[AIN] = data
            if EXTF in replacements:
                data = pair.bounded(replacements[EXTF], len(metadata) + pair.EXTF_LIMIT + 32)
                _, header, native = BattleLog.projection(data)
                if header != metadata:
                    raise FormatError('metadata', 'Actor projection changed')
                pair.equivalent_text(BattleLog(), metadata + blobs[EXTF], data, OPTIONS)
                blobs[EXTF] = native
        except FormatError as error:
            raise GameAssetError('metadata', str(error)) from error
        self.stable(sources, index, config, context)
        for key in (AIN, EXTF):
            write(outputs[key], blobs[key])


class NativeLog(BattleLog):
    # The patch writer receives only EXTF. Compare the native actor IDs without an AIN projection.
    @staticmethod
    def projection(raw):
        _, state, _ = decode(raw)
        names = {s.leaf.path[2]:s.leaf.path[2] for s in (*state.rows, *(a for a,_ in state.aliases))}
        return names, b'', raw
