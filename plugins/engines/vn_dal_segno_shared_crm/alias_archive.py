# SPDX-License-Identifier: GPL-3.0-only
"""Copy-on-edit CRXJ sprites with a pinned source graph and stable SDK keys."""
from collections.abc import Mapping
from hashlib import sha256
from struct import pack, pack_into

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError

from plugins.vn_circus_crx.dal_segno_crm_archive import MAX, VARIANT as OLD_VARIANT, SpriteArchive
from plugins.vn_circus_crx.dal_segno_crm_image import MAX_FRAME_BYTES, WRAPPER, crop, setup_image, unwrap
from plugins.vn_circus_crx.ending_pck import aliases, read, size, write


CODEC = 'vn_circus_crx:dal-segno-copy-on-edit-alias-archive'
VARIANT = 'dal-segno-crxb-copied-native-delta-v1'
LEGACY = {'variant': OLD_VARIANT}


def reject(code, message):
    raise GameAssetError(code, message)


def normalized(source, slot):
    raw = bytearray(read(source, slot.offset, slot.extent))
    if slot.base is not None:
        pack_into('<I', raw, 8, 0)
    if slot.delta is not None:
        pack_into('<I', raw, 40, 0)
    return bytes(raw)


def graph_pin(source, state, alias_pairs, editable, owners=None):
    layout = sha256(state.directory[:16])
    owners = {} if owners is None else owners
    live = {slot.delta for slot in state.slots if slot.delta is not None}
    count = len(state.slots)
    if any(n >= count or target >= count for n, target in alias_pairs.items()) or any(n >= count for n in editable):
        reject('layout', 'Pinned sprite decisions exceed the native slot range')
    for slot in state.slots:
        n = slot.ordinal
        base = state.slots[slot.base] if slot.base is not None else None
        directory_at = 16 + 32 * n
        layout.update(state.directory[directory_at + 4:directory_at + 32])
        layout.update(pack('<HH', state.physical[n], 65535 if base is None else base.ordinal))
        if n in alias_pairs:
            owner = state.slots[alias_pairs[n]]
            if (slot.marker not in (b'CRXJ', b'CRXD') or base is None or owner.marker != b'CRXD'
                    or owner.ordinal in alias_pairs or owner.ordinal in editable or owner.base == base.ordinal
                    or slot.marker == b'CRXJ' and slot.delta != owner.ordinal):
                reject('graph', 'An admitted alias or its shared native owner changed identity')
            expected = read(source, owner.offset + 32, 40)
            if slot.marker == b'CRXD' and read(source, slot.offset + 32, 40) != expected:
                reject('graph', 'The copied sprite delta must keep the original native descriptor')
            layout.update(b'A' + pack('<H', owner.ordinal) + normalized(source, slot)[:32] + expected)
        elif n in owners:
            if slot.marker != b'CRXD' or base is None:
                reject('graph', 'A detachable delta owner changed its native kind')
            actual = read(source, slot.offset + 32, slot.extent - 32)
            if n in live and sha256(actual).hexdigest() != owners[n]:
                reject('graph', 'A modified delta owner still has attached aliases')
            layout.update(b'D' + normalized(source, slot)[:72] + bytes.fromhex(owners[n]))
        elif n in editable:
            if slot.marker not in (b'CRXG', b'CRXD'):
                reject('graph', 'Existing native editable sprite became a shared alias')
            width = 40 if base is None else 72
            layout.update(b'E' + normalized(source, slot)[:width])
        else:
            body = normalized(source, slot)
            layout.update(b'R' + pack('<I', len(body)) + body)
    return layout.hexdigest()


def facts(config):
    if not isinstance(config, Mapping) or set(config) != {'variant', 'aliases', 'editable', 'graph'} or config['variant'] != VARIANT:
        reject('config', 'Select an exact Dal Segno sprite graph')
    pairs, editable, graph = config['aliases'], config['editable'], config['graph']
    if (type(pairs) not in (list, tuple) or not 1 <= len(pairs) <= 512
            or type(editable) not in (list, tuple) or len(editable) > 512
            or type(graph) is not str or len(graph) != 64 or any(char not in '0123456789abcdef' for char in graph)):
        reject('config', 'Sprite graph configuration exceeds its bounded roster')
    valid_ordinal = lambda value: type(value) is int and 0 <= value < 512
    if (any(type(row) not in (list, tuple) or len(row) != 2 or not all(map(valid_ordinal, row)) for row in pairs)
            or not all(map(valid_ordinal, editable))):
        reject('config', 'Sprite graph entries have invalid ordinals')
    mapping, independent = dict(pairs), frozenset(editable)
    if (len(mapping) != len(pairs) or len(independent) != len(editable) or set(mapping) & independent
            or any(target in mapping or target in independent for target in mapping.values())):
        reject('config', 'Sprite graph roles must be distinct')
    return mapping, independent, graph


class CopiedAliasArchive(SpriteArchive):
    codec_id = CODEC

    def __init__(self, check=lambda: None):
        super().__init__(check)
        self.legacy = SpriteArchive(check)

    @staticmethod
    def validate_config(config):
        facts(config)

    @staticmethod
    def layout_config(config):
        return *facts(config), {}

    def inspect(self, source, config):
        alias_pairs, editable, expected, owners = self.layout_config(config)
        normal = self.legacy.inspect(source, LEGACY)
        native = normal.state
        if graph_pin(source, native, alias_pairs, editable, owners) != expected:
            reject('graph', 'Sprite names, geometry or protected native bytes do not match the pinned graph')
        members = []
        for old, slot in zip(normal.members, native.slots, strict=True):
            n = slot.ordinal
            enabled = n in alias_pairs or n in editable or n in owners
            if n in alias_pairs or n in owners:
                difference = native.slots[slot.delta] if slot.delta is not None else slot
                base = native.slots[slot.base]
                size_ = WRAPPER.size + base.extent + difference.extent - 32
            elif enabled:
                if not old.state:
                    reject('graph', 'A pinned independent sprite gained a native dependent')
                size_ = old.size
            else:
                size_ = slot.extent
            members.append(ArchiveMember(old.key, ('editable/' if enabled else 'linked/') + slot.name, size_, enabled))
        return ArchiveIndex(self.codec_id, tuple(members), native)

    @staticmethod
    def member_bytes(source, exact, member):
        slot = exact.state.slots[int(member.key.rsplit('-', 1)[1])]
        if slot.marker != b'CRXJ' or not member.state:
            return SpriteArchive.member_bytes(source, exact, member)
        underlay, diff = (exact.state.slots[n] for n in (slot.base, slot.delta))
        base = read(source, underlay.offset, underlay.extent)
        delta = read(source, diff.offset + 32, diff.extent - 32)
        _, base_rect = setup_image(base, 0)
        _, crop_rect = setup_image(delta, 2)
        crop(*crop_rect, base_rect)
        return WRAPPER.pack(b'DSC1', len(base), len(delta)) + base + delta

    def rebuild(self, source, index, replacements, output, config):
        if not isinstance(replacements, Mapping) or aliases(source, output) or size(output):
            reject('stream', 'Sprite rebuild requires independent streams and an empty destination')
        baseline = self.current(source, index, config)
        native = baseline.state
        choices = {}
        for key, replacement in replacements.items():
            member = baseline.member(key)
            slot = native.slots[int(key.rsplit('-', 1)[1])]
            if (not member.state or aliases(replacement, source) or aliases(replacement, output)
                    or size(replacement) > MAX_FRAME_BYTES):
                reject('variant', 'Select a bounded independently editable sprite')
            prior = self.member_bytes(source, baseline, member)
            requested = read(replacement, 0, size(replacement))
            if prior == requested:
                continue
            old_base, old_delta = unwrap(prior)
            base, delta = unwrap(requested)
            if slot.base is None:
                if delta or base[:40] != old_base[:40]:
                    reject('layout', 'Base sprite descriptor changed')
                setup_image(base, 0)
                choices[slot.ordinal] = base
            else:
                if base != old_base or delta[:40] != old_delta[:40]:
                    reject('layout', 'The replacement changed the native base or crop descriptor')
                setup_image(delta, 2)
                choices[slot.ordinal] = read(source, slot.offset, 32) + delta
        self.detach_dependents(source, native, choices)
        directory = bytearray(native.directory)
        positions = {}
        position = len(directory)
        for n in native.physical:
            positions[n] = position
            pack_into('<I', directory, 16 + 32 * n, position)
            position += len(choices[n]) if n in choices else native.slots[n].extent
        if position > MAX:
            reject('limit', 'Rebuilt sprite archive exceeds its native extent')
        write(output, bytes(directory))
        for n in native.physical:
            self.check()
            slot = native.slots[n]
            payload = bytearray(choices[n] if n in choices else read(source, slot.offset, slot.extent))
            if slot.base is not None:
                pack_into('<I', payload, 8, positions[slot.base])
            if slot.delta is not None and n not in choices:
                pack_into('<I', payload, 40, positions[slot.delta])
            write(output, bytes(payload))
        self.current(source, baseline, config)

    def detach_dependents(self, source, native, choices):
        pass


def initial_config(source):
    original = SpriteArchive().inspect(source, LEGACY)
    alias_pairs = {slot.ordinal: slot.delta for slot in original.state.slots if slot.delta is not None}
    editable = [slot.ordinal for row, slot in zip(original.members, original.state.slots, strict=True) if row.state]
    return {'variant': VARIANT, 'aliases': [list(row) for row in alias_pairs.items()], 'editable': editable,
            'graph': graph_pin(source, original.state, alias_pairs, editable)}
