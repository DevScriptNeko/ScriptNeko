# SPDX-License-Identifier: GPL-3.0-only
"""Exact-edition display-sink strings, one isolated caption and native atlases.

The reviewed program/metadata prefix is immutable except the single approved
caption PushString operand and the typed relocation of its prototype VARI name.
No code is evaluated. Original control strings and all old resource IDs survive.
"""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import json
import struct

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError
from .native_story_archive import NativeStoryAndAtlasArchive, Snapshot, fail
from .native_safety import configuration, mapping
from ._native_txtr.growing_archive import VARIANT as ATLAS
from ._native_txtr.strg_growth import rebuild as rebuild_strings, MAX_LITERAL
from ._native_txtr.prefix_archive import _empty_output, _separate, _size, _write, _closed_output, CHUNK
from .caption_growth import Scope, guard, rebuild as rebuild_caption
from .preformat_literals import PreformatLiterals, VARIANT as COMMANDS
from .strg_display_literals import StrgDisplayLiterals, VARIANT as DISPLAY

ID = 'vn_gamemaker_red_strings:reviewed-ui-story-atlas-growth'
VARIANT = 'red-strings-reviewed-ui151-caption-callsite-txtr8-growth-v1'
CAPTION = 'caption-shaker-create-12'
SCOPE_SHA256 = 'b624e25447db50fc68a7ce7c466bac5e1f8970ec196167af0d6fb8a604eb80f8'


def reviewed_scope():
    path = Path(__file__).with_name('reviewed_ui_scope.json')
    with path.open('rb') as source:
        raw = source.read(32769)
    # Normalize checkout line endings only; the reviewed canonical LF bytes,
    # including every numeric allowlist and mask, must otherwise be identical.
    canonical = raw.replace(b'\r\n', b'\n')
    if (len(raw) > 32768 or b'\r' in canonical
            or sha256(canonical).hexdigest() != SCOPE_SHA256):
        fail('scope', 'Reviewed native UI numeric scope differs from the pinned provider edition')
    return json.loads(canonical)


_SCOPE = reviewed_scope()
_FIELDS = {row['id']: row for row in _SCOPE['fields']}
_CAPTION_SCOPE = Scope(**_SCOPE['caption'])


class NativeReviewedUiAndAtlasArchive(NativeStoryAndAtlasArchive):
    codec_id = ID
    caption_names = {CAPTION:'native-captions/shaker-create-12.txt'}

    @staticmethod
    def config(config):
        try:
            value = configuration(config)
        except ValueError as error:
            raise GameAssetError('config', 'Unstable reviewed native UI configuration') from error
        if value != {'variant': VARIANT}:
            fail('config', 'Select the exact reviewed native UI and caption variant')
        return value

    @staticmethod
    def formatter(identity):
        if _FIELDS[identity]['format'] == 'preformat':
            return PreformatLiterals(), {'variant': COMMANDS}
        return StrgDisplayLiterals(), {'variant': DISPLAY}

    def reviewed_records(self, raw):
        checked, records, caption_id = guard(raw, _CAPTION_SCOPE)
        return checked, records, {CAPTION:caption_id}

    def reviewed_count(self):
        return _CAPTION_SCOPE.original_count

    def rebuild_captions(self, raw, captions):
        return rebuild_caption(raw, captions[CAPTION], _CAPTION_SCOPE) if CAPTION in captions else raw

    def material(self, private, size, digest):
        # The parent snapshots and closes the source lease before any consumer
        # sees bytes. The private parser retains all original native structures.
        child = self.leaf._parse(private, size, digest)
        private.seek(0); pieces = []
        for at in range(0, size, CHUNK):
            self.check(); part = private.read(min(CHUNK, size-at))
            if type(part) is not bytes or len(part) != min(CHUNK, size-at):
                fail('stream', 'Reviewed UI source was truncated')
            pieces.append(part)
        raw = b''.join(pieces)
        checked, records, captions = self.reviewed_records(raw)
        if checked != child:
            fail('snapshot', 'Independent reviewed UI native indexes differ')
        frozen = sha256()
        for identity, (_, value) in enumerate(records[:self.reviewed_count()]):
            if identity not in _FIELDS:
                frozen.update(struct.pack('<II', identity, len(value))); frozen.update(value)
        if frozen.hexdigest() != _SCOPE['frozen_unselected_values_sha256']:
            fail('control', 'An unselected native string or metadata name changed')
        for identity, pin in _SCOPE['frozen_control_sha256'].items():
            if sha256(records[int(identity)][1]).hexdigest() != pin:
                fail('control', 'A shared native comparison or routing string changed')
        views = {m.key: (m.name, raw[m.state.start:m.state.start+m.size]) for m in child.members}
        for identity in sorted(_FIELDS):
            value = records[identity][1]; codec, config = self.formatter(identity)
            codec.parse(value, config)
            extension = 'ute' if _FIELDS[identity]['format'] == 'preformat' else 'txt'
            views[f'string-{identity}'] = (f'native-strings/{identity:05d}.{extension}', value)
        for key, identity in captions.items():
            caption = records[identity][1]
            StrgDisplayLiterals().parse(caption, {'variant': DISPLAY})
            views[key] = (self.caption_names[key], caption)
        members = tuple(ArchiveMember(k, n, len(v)) for k, (n, v) in views.items())
        state = Snapshot(size, digest, tuple((k, n, len(v), sha256(v).hexdigest()) for k, (n, v) in views.items()))
        return raw, child, views, ArchiveIndex(self.codec_id, members, state)

    def rebuild(self, source, index, replacements, output, config):
        selected = self.config(config); _empty_output(source, output)
        if type(index) is not ArchiveIndex or type(index.state) is not Snapshot:
            fail('snapshot', 'Expected the original reviewed native UI index')
        with self.leaf._snapshot(source, (index.state.size, index.state.digest)) as (private, size, digest):
            raw, child, views, fresh = self.material(private, size, digest); self.same_index(index, fresh)
            try:
                targets = mapping(replacements, len(views))
            except ValueError as error:
                raise GameAssetError('mapping', 'Unstable reviewed native UI replacements') from error
            if set(targets)-set(views):
                fail('member', 'Unknown reviewed native UI replacement')
            images, text, captions = {}, {}, {}
            for key, stream in targets.items():
                _separate(source, stream); _separate(output, stream); length = _size(stream)
                if key.startswith('texture-'):
                    images[key] = BytesIO(self.leaf._target(stream, length)); continue
                if not 1 <= length <= MAX_LITERAL:
                    fail('limit', 'Native UI replacement exceeds1MiB')
                stream.seek(0); parts = []
                for at in range(0, length, CHUNK):
                    self.check(); data = stream.read(min(CHUNK, length-at))
                    if type(data) is not bytes or len(data) != min(CHUNK, length-at):
                        fail('stream', 'Native UI replacement was truncated')
                    parts.append(data)
                value = b''.join(parts)
                if stream.read(1) != b'' or _size(stream) != length:
                    fail('stream', 'Native UI replacement extent changed')
                if key in self.caption_names:
                    codec, settings = StrgDisplayLiterals(), {'variant': DISPLAY}
                else:
                    identity = int(key.removeprefix('string-')); codec, settings = self.formatter(identity)
                    # These native defaults pass through translate(). A new
                    # percent key would change a lookup, not just displayed text.
                    if _FIELDS[identity]['role'] == 'ini_human_default' and b'%' in value:
                        fail('control', 'Native human defaults cannot introduce translation lookup keys')
                before = codec.parse(views[key][1], settings); after = codec.parse(value, settings)
                if (tuple(u.key for u in before.units) != tuple(u.key for u in after.units)
                        or codec.render(before, {u.key:u.source for u in after.units}, settings) != value):
                    fail('metadata', 'Native UI edit changed frozen controls or layout')
                if key in self.caption_names:
                    captions[key] = value
                else:
                    text[identity] = value
            intermediate = BytesIO()
            self.leaf.rebuild(BytesIO(raw), child, images, intermediate, {'variant': ATLAS})
            result = rebuild_strings(intermediate.getvalue(), text, selected_ids=tuple(_FIELDS), cancellation=self.check)
            result = self.rebuild_captions(result, captions)
            # Re-open all native views after both independent relocations. This
            # validates source-program guards as well as every requested value.
            _, _, final_views, _ = self.material(BytesIO(result), len(result), sha256(result).hexdigest())
            expected = {key:(images[key].getvalue() if key in images else
                             captions[key] if key in captions else
                             text[int(key.removeprefix('string-'))] if key.startswith('string-') and int(key.removeprefix('string-')) in text else value)
                        for key, (_, value) in views.items()}
            if {k:v for k, (_,v) in final_views.items()} != expected:
                fail('identity', 'Fresh native UI views differ from requested targets')
            self.same_index(index, fresh)
            if self.config(config) != selected:
                fail('config', 'Native UI configuration changed before publication')
            for at in range(0, len(result), CHUNK):
                self.check(); _write(output, result[at:at+CHUNK])
            _closed_output(output, len(result)); self.same_index(index, fresh)
            if self.config(config) != selected:
                fail('config', 'Native UI configuration changed during publication callbacks')
