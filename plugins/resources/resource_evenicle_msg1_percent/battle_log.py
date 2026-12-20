# SPDX-License-Identifier: GPL-3.0-only
"""Optional Evenicle battle-log templates, preserving native voice links and control order."""
from collections.abc import Mapping
from hashlib import sha256
import re
from struct import pack

from plugins.vn_alicesoft_system4 import evenicle_extf_alias_union as tree
from plugins.vn_alicesoft_system4 import evenicle_extf_battle as ex
from plugins.vn_alicesoft_system4 import evenicle_battle_actors_union as pair
from plugins.vn_alicesoft_system4.afa2 import aliases, size, write
from plugins.vn_alicesoft_system4.joint_ain_codec import read_names
from scriptneko.sdk import ArchiveIndex, ArchiveMember, Document, FormatError, GameAssetError, Unit
from .plugin import GuardedEvenicle, CONFIG
from .carrier import GuardedEveniclePackage

FORMAT = 'resource_evenicle_msg1_percent:battle-log-and-speech'
PACKAGE = 'resource_evenicle_msg1_percent:paired-battle-log'
OPTIONS = {'variant': 'evenicle-battle-log-17-v1'}
TOKEN = re.compile(r'\[<@[^@<>\[\]\x00-\x20]+@>\]|<@[^@<>\[\]\x00-\x20]+@>')
PIN = '4fb36bb5fce01075c0cbc6e86a7fe7340085b89819411ca14a91f8b40a4c24fa'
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
    state = tree.Snapshot(start, end, rows, tree.linked_pairs(plain, start, end))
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
    projection = staticmethod(pair.projection)
    api_version, version, format_id = 1, '1.0.0', FORMAT

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != OPTIONS:
            raise FormatError('config', 'Select the exact Steam battle log recipe')

    def parse(self, raw, config):
        self.validate_config(config)
        names, _, native = self.projection(raw)
        _, state, fields = decode(native)
        speech = (*state.rows, *(a for a, _ in state.aliases))
        if {s.leaf.path[2] for s in speech} != set(names):
            raise FormatError('layout', 'Unknown actor in battle speech')
        units = [Unit(s.key, s.leaf.value, speaker=names[s.leaf.path[2]], order=i)
                 for i, s in enumerate(speech)]
        for key, (_, _, _, text) in fields.items():
            units.append(Unit(key, text, order=len(units)))
        return Document(FORMAT, raw, tuple(units), state)

    def render(self, document, translations, config):
        if type(document) is not Document or not isinstance(translations, Mapping) or len(translations) > 932:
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
            metadata = pair.encode_names(read_names(data))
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
                pair.equivalent_text(GuardedEvenicle(), blobs[AIN], data, CONFIG)
                if pair.encode_names(read_names(data)) != metadata:
                    raise FormatError('metadata', 'Actor table changed')
                blobs[AIN] = data
            if EXTF in replacements:
                data = pair.bounded(replacements[EXTF], len(metadata) + pair.EXTF_LIMIT + 32)
                _, header, native = pair.projection(data)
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
