# SPDX-License-Identifier: GPL-3.0-only
"""Combine the exact English FaceManager roster and core Silver Case resource family."""

from io import BytesIO
import json
from struct import pack_into

from .face_contact_archive import (
    CONFIG as FACE_CONFIG, KEY, MAX_PROJECTION, NAME, SilverCaseFaceNamesArchive, State, projection,
)
from .face_contact_names import rebuild as rebuild_faces
from plugins.vn_unity_container.archive import _aliases, _size, _write
from plugins.vn_unity_container.freeze import configuration, mapping
from plugins.vn_unity_container.projection import Projection
from plugins.vn_unity_container.silver_case_contact import CONFIG as CONTACT_CONFIG, SilverCaseContactLabels
from plugins.vn_unity_container.silver_case_resources import CONTACTS
from plugins.vn_unity_container.silver_case_ui_package import ASSET, SIDECAR, SilverCaseResourcesCrunchPackage
from plugins.vn_unity_container.v15_wire import Refusal
from scriptneko.sdk import ArchiveIndex, ArchiveMember, FormatError, GameAssetError


PACKAGE = 'vn_silver_case_face_names:silver-core-ui-and-linked-face-names'
FACE_APPEND_LIMIT = 1024**2


class SilverCaseFaceResources(SilverCaseResourcesCrunchPackage):
    codec_id = PACKAGE

    def __init__(self, cancellation=None):
        super().__init__(cancellation)
        self.faces = SilverCaseFaceNamesArchive()
        self.faces.native = self.serialized

    def inspect(self, sources, config, *, context):
        index = super().inspect(sources, config, context=context)
        if context.source_locale != 'en':
            return index
        face = self.faces.inspect(sources[ASSET], FACE_CONFIG).state
        if any(member.key == KEY or member.name == NAME for member in index.members):
            raise GameAssetError('identity', 'Linked face names overlap a base resource member')
        member = ArchiveMember(KEY, NAME, len(face.payload), face)
        return ArchiveIndex(self.codec_id, index.members + (member,), index.state)

    def project(self, sources, member, output):
        if type(member.state) is State:
            _write(output, member.state.payload)
            return
        super().project(sources, member, output)

    def capture(self, incoming, streams, limit):
        if any(_aliases(incoming, stream) for stream in streams):
            raise GameAssetError('stream', 'Contact text replacements require independent streams')
        size = _size(incoming)
        if not 0 < size <= limit:
            raise GameAssetError('limit', 'Contact text exceeds its verified replacement limit')
        raw = self.serialized.read(incoming, 0, size)
        if self.serialized.read(incoming, 0, size) != raw or _size(incoming) != size:
            raise GameAssetError('conflict', 'Contact text changed during capture')
        return raw

    def face_edits(self, raw, original):
        try:
            rows = json.loads(raw)
            stock = json.loads(original)
            if type(rows) is not list or len(rows) != len(stock):
                raise ValueError('Contact roster length changed')
            parsed = []
            for before, after in zip(stock, rows, strict=True):
                if type(after) is not dict or set(after) != {'id', 'name'} or before['id'] != after['id']:
                    raise ValueError('Contact roster IDs changed')
                parsed.append((after['id'], after['name']))
            if projection(parsed) != raw:
                raise ValueError('Noncanonical contact roster encoding')
            return {before['name']: after['name'] for before, after in zip(stock, rows, strict=True)}
        except (UnicodeError, ValueError, TypeError) as error:
            raise GameAssetError('identity', 'Keep the original ordered face-name projection') from error

    def contact_targets(self, sources, index, replacements, affected, streams):
        changed = set()
        adapter = SilverCaseContactLabels()
        for key in affected:
            member = index.member(key)
            record = member.state
            captured = self.capture(replacements[key], streams,
                                    self.max_text_replacement_size(record) + len(record.envelope))
            if not captured.startswith(record.envelope):
                raise GameAssetError('metadata', 'Original Contact package locale marker changed')
            native = captured[len(record.envelope):]
            prior = self.serialized.read(sources[ASSET], record.offset, member.size - len(record.envelope))
            self.validate_text_replacement(record, prior, native)
            try:
                changed.update(unit.source for unit in adapter.parse(captured, CONTACT_CONFIG).units)
            except FormatError as error:
                raise GameAssetError('identity', 'The edited Contact title roster is invalid') from error
            replacements[key] = BytesIO(captured)
        return changed

    def face_projection(self, sources, native, changes):
        state = native.state
        prefix = bytearray(state.prefix)
        cursor = state.size - state.data_offset
        appended = []
        for member in native.members:
            if member.key not in changes:
                continue
            raw = changes[member.key]
            pad = (-cursor) % 8
            cursor += pad
            if member.state.size_field != member.state.offset_field + 4:
                raise GameAssetError('identity', 'Face object metadata offsets no longer use the verified v15 shape')
            if cursor > 0xffffffff:
                raise GameAssetError('limit', 'Face object offset exceeds the native v15 limit')
            pack_into('<II', prefix, member.state.offset_field, cursor, len(raw))
            appended.extend(((bytes(pad), 0, pad), (raw, 0, len(raw))))
            cursor += len(raw)
        final = state.data_offset + cursor
        if not (0 < final - state.size <= FACE_APPEND_LIMIT and final <= min(self.max_source, 0xffffffff)
                and final + _size(sources[SIDECAR]) <= self.max_group):
            raise GameAssetError('limit', 'Appended face objects exceed the verified native group capacity')
        pack_into('>I', prefix, 4, final)
        parts = ((bytes(prefix), 0, len(prefix)), (sources[ASSET], state.data_offset, state.size-state.data_offset))
        return {ASSET: Projection(parts + tuple(appended)), SIDECAR: sources[SIDECAR]}

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        try:
            config = configuration(config)
            sources, outputs, replacements = mapping(sources, 2), mapping(outputs, 2), dict(mapping(replacements))
        except ValueError as error:
            raise GameAssetError('mapping', 'Mixed contact resource inputs cannot be captured') from error
        fresh = self.checked(sources, index, config, context)
        native = fresh.state.asset_index
        affected = {member.key for member in native.members
                    if member.key in replacements and member.state.path_id in CONTACTS}
        face_requested = KEY in replacements
        face_raw = replacements.pop(KEY, None)
        if face_requested and face_raw is None:
            raise GameAssetError('stream', 'A face-name change needs a binary projection stream')
        if face_raw is None and not affected:
            return super().rebuild(sources, fresh, replacements, outputs, config, context=context)
        if (set(outputs) != set(sources) or any(_aliases(output, source) for output in outputs.values()
                for source in sources.values())):
            raise GameAssetError('stream', 'Mixed contact resources require distinct complete outputs')
        streams = (*sources.values(), *outputs.values())
        face = (fresh.member(KEY).state if context.source_locale == 'en' or face_raw is not None
                else self.faces.inspect(sources[ASSET], FACE_CONFIG).state)
        old_names = {row['name'] for row in json.loads(face.payload)}
        routed = self.contact_targets(sources, fresh, replacements, affected, streams)
        if old_names & routed:
            raise GameAssetError('contact_alias', 'A Contact title must remain distinct from the original FaceManager roster')
        if face_raw is None:
            return super().rebuild(sources, fresh, replacements, outputs, config, context=context)
        raw = self.capture(face_raw, streams, MAX_PROJECTION)
        edits = self.face_edits(raw, face.payload)
        try:
            original = dict(face.original)
            revised = rebuild_faces(original, edits, face.edits_blocked_by_other_routes | routed)
        except (Refusal, UnicodeError) as error:
            raise GameAssetError('contact_alias', 'Face names must retain distinct, valid labels across both contact routes') from error
        changes = {key: revised[path] for path, key in face.keys if original[path] != revised[path]}
        if not changes:
            return super().rebuild(sources, fresh, replacements, outputs, config, context=context)
        projected = self.face_projection(sources, native, changes)
        intermediate = self.inspect(projected, config, context=context)
        super().rebuild(projected, intermediate, replacements, outputs, config, context=context)
        self.checked(sources, fresh, config, context)
