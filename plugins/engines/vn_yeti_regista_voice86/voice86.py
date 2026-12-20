# SPDX-License-Identifier: GPL-3.0-only
"""Root Double 1035581 supplemental text and local source labels.

Mode 1 is also used for prose. Attach it as a source label only in the two
pinned 86/44/45 records or as the first part of a paired 86/86 record.
A label describes the source at this location, never a deduced cast identity.
"""
from collections.abc import Mapping
from dataclasses import dataclass, replace
import re
from struct import pack_into, unpack_from

from plugins.vn_yeti_regista_rare_actors import rare_actor_sdk as prior
from scriptneko.sdk import ArchiveIndex, Document, FormatError, GameAssetError, Unit

base = prior.baseline
sn = base.sn_text
PROFILE = ('profile_root_double_native:windows-steam-438130-en-full-static-art-and-source-labels', '1.5.0')
TEXT = 'vn_yeti_regista_voice86:root-double-source-text'
ARCHIVE = 'vn_yeti_regista_voice86:root-double-source-sn'
CONFIG = {'variant': 'root-double-1035581-voice86-v1'}
LABEL_SHA = '27d3995b7e56a919f23538fc7f5278ecbc1b294ef26fb4028ae124abd2b828de'
DIRECT = {10772: 1012, 10824: 1013}
RECORD = re.compile(rb'\x86(?:\x01\x00\xff\xff|\x02\x00..)(....)', re.S)


@dataclass(frozen=True)
class Record:
    at: int
    mode: int
    cue: int
    target: int
    text: str


def records(scene, fields):
    if not fields:
        return
    start, = unpack_from('<I', scene)
    bound = min(unpack_from('<I', scene, f.reference)[0] for f in fields)
    for m in RECORD.finditer(scene, start, bound):
        mode = scene[m.start() + 1]
        cue, target = unpack_from('<HI', scene, m.start() + 3)
        if mode == 2 and cue >= 26880:
            continue
        if not m.end() < target < len(scene) or scene[target - 1]:
            continue
        end = sn.string_boundary(scene, target, m.end())
        text = scene[target:end].decode('ascii')
        sn.require(text.isprintable(), 'Unexpected 86 text')
        yield Record(m.start(), mode, cue, target, text)


def project(scene):
    old = tuple(base.fields(scene))
    units = prior.source_links(scene, old)
    fields = {f.key: f for f in units}
    shared = {unpack_from('<I', scene, f.reference)[0]: f.key for f in units}
    slots = {r.at: r for r in records(scene, old)}
    aliases = {}
    labels = {}
    extras = []
    for r in slots.values():
        if r.mode == 1 and r.at + 9 in slots and slots[r.at + 9].mode == 2:
            continue
        if r.mode == 1 and scene.startswith(b'\x44\x0a\x00', r.at + 9):
            cue = DIRECT.get(r.at)
            pos = r.at + 15
            key = f'command-{pos:08x}'
            sn.require(cue is not None and r.text.isascii() and sn.digest(r.text.encode()) == LABEL_SHA
                       and scene[r.at + 9:pos] == b'\x44\x0a\x00' + cue.to_bytes(2, 'little') + b'\x59'
                       and key in fields and fields[key].speaker is None and fields[key].reference == pos + 5,
                       'Unverified 86/44/45 label')
            labels[key] = r.text
            continue
        prev = slots.get(r.at - 9)
        label = prev.text if r.mode == 2 and prev and prev.mode == 1 else None
        if r.target in shared:
            key = shared[r.target]
            sn.require(key.startswith('85-') and key not in aliases and r.text == fields[key].text,
                       'Unexpected text pointer alias')
            aliases[key] = r.at + 5
            if label:
                labels[key] = label
        else:
            extras.append(base.TextField(f'86-{r.at:08x}', r.at + 5, r.text, label, editable_inline=True))
    prior_fields = tuple(replace(f, speaker=labels[f.key]) if f.key in labels else f for f in units)
    return prior_fields + tuple(extras), aliases


def fields(scene):
    return project(scene)[0]


def patch(scene, edits):
    items, aliases = project(scene)
    keys = {f.key for f in items}
    sn.require(isinstance(edits, Mapping) and edits.keys() <= keys, 'Unknown text key')
    old = {k: v for k, v in edits.items() if not k.startswith('86-')}
    data = bytearray(base.patch(scene, old) if old else scene)
    for f in items:
        target = edits.get(f.key, f.text)
        if target == f.text:
            continue
        if f.key in aliases:
            data[aliases[f.key]:aliases[f.key] + 4] = data[f.reference:f.reference + 4]
        elif f.key.startswith('86-'):
            sn.require(type(target) is str and target.isascii() and target.isprintable() and target.strip()
                       and len(target) <= 2000 and base.permitted_inline(f.text, target),
                       'Preserve nonempty 86 text and native controls')
            pack_into('<I', data, f.reference, len(data))
            data.extend(target.encode('ascii') + b'\0')
    data.extend(bytes((len(scene) - len(data)) % base.sn_compact.WINDOW))
    sn.require(len(data) <= sn.MAX_MEMBER, 'Scene exceeds native limit')
    rebuilt = bytes(data)
    reopened, new_aliases = project(rebuilt)
    expected = tuple(replace(f, text=edits.get(f.key, f.text)) for f in items)
    sn.require(new_aliases == aliases and reopened == expected, '86 field or source label mismatch')
    return rebuilt


class VoiceScene:
    api_version = 1
    version = '1.0.0'
    format_id = TEXT

    def validate_config(self, value):
        if value != CONFIG:
            raise FormatError('config', 'Select Root Double 1035581 source labels')

    def parse(self, raw, value):
        self.validate_config(value)
        try:
            rows, _ = project(raw)
            units = tuple(Unit(f.key, f.text, speaker=f.speaker, order=i) for i, f in enumerate(rows))
            return Document(TEXT, raw, units, sn.digest(raw))
        except ValueError as exc:
            raise FormatError('scene', 'Unqualified Root Double source fields') from exc

    def render(self, document, translations, value):
        self.validate_config(value)
        if type(document) is not Document or document != self.parse(document.raw, value) or document.state != sn.digest(document.raw):
            raise FormatError('snapshot', 'Changed source document')
        try:
            return patch(document.raw, translations)
        except ValueError as exc:
            raise FormatError('text', 'Invalid Root Double edit') from exc


class VoiceArchive(base.RootDoubleInlineArchive):
    codec_id = ARCHIVE
    version = '1.0.0'

    def validate_config(self, value):
        if value != CONFIG:
            raise GameAssetError('config', 'Select Root Double 1035581 source archive')

    def inspect(self, source, value):
        self.validate_config(value)
        ix = base.RootDoubleInlineArchive(self.cancellation).inspect(source, base.SETTINGS)
        if ix.state.packed_digest != sn.STOCK:
            # Export validation re-opens changed scenes. Rebuild still requires stock.
            total = named = 0
            try:
                for m in ix.members:
                    self.cancellation.check()
                    rows = fields(ix.state.group[int(m.key)])
                    total += len(rows)
                    named += sum(bool(r.speaker) for r in rows)
            except ValueError as exc:
                raise GameAssetError('scene', 'Unqualified changed Root Double scene') from exc
            if (total, named) != (64916, 36443):
                raise GameAssetError('stock', 'Unexpected Root Double source labels')
        return ArchiveIndex(ARCHIVE, ix.members, ix.state)

    def snapshot(self, source, index, value):
        self.validate_config(value)
        raw = self.read_stock(source)
        if (type(index) is not ArchiveIndex or index.codec_id != ARCHIVE
                or type(index.state) is not base.ArchiveSnapshot
                or sn.digest(raw) != index.state.packed_digest):
            raise GameAssetError('snapshot', 'Stock changed after opening')
        return raw, index.state.group

    def rebuild(self, source, index, replacements, output, value):
        raw, original = self.snapshot(source, index, value)
        if index.state.packed_digest != sn.STOCK:
            raise GameAssetError('stock', 'Rebuild requires stock 1035581')
        if not isinstance(replacements, Mapping) or replacements.keys() - {m.key for m in index.members}:
            raise GameAssetError('member', 'Unknown scene')
        revised = list(original)
        try:
            sn.require(sn.digest(sn.pack_scenes(original)) == sn.BODY, 'Changed archive snapshot')
            for key, stream in replacements.items():
                self.cancellation.check()
                size = base.size(stream)
                sn.require(0 < size <= sn.MAX_MEMBER, 'Invalid scene size')
                candidate = base.read(stream, 0, size)
                items, _ = project(candidate)
                sn.require(patch(original[int(key)], {f.key: f.text for f in items}) == candidate,
                           'Scene changed outside editable fields')
                revised[int(key)] = candidate
            result = raw if tuple(revised) == original else base.sn_repack_policy.build(raw, original, revised)[0]
        except ValueError as exc:
            raise GameAssetError('scene', 'Unqualified scene change') from exc
        base.write(output, result)
