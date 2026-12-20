# SPDX-License-Identifier: GPL-3.0-only
"""Preserve exact Sound of Drop actors while allowing one native window-title edit."""

from collections.abc import Mapping
from io import BytesIO

from scriptneko.sdk import ArchiveIndex, ArchiveMember, FormatError, GameAssetError

from .archive import aliases, length
from .english_window_title import actor_declaration
from .loader_package import capture
from .sound_drop_actor import DECLARATION, MAX_DOC, RPA, Snapshot, SoundDropArchive, prefix, projected, split


CONFIG = {"variant": "sound-drop-window-title-actor-archive-v1"}
ACTOR_SOURCE_LIMIT = 128 * 1024


class SoundDropWindowArchive(SoundDropArchive):
    codec_id = "vn_renpy_container:sound-drop-window-title-actor-archive"

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            raise GameAssetError("config", "Select the exact Sound of Drop window-title archive variant.")

    @staticmethod
    def stable_metadata(raw):
        try:
            return actor_declaration(raw)
        except FormatError as error:
            raise GameAssetError("speaker_metadata", "Sound of Drop actor data differs outside the English window title.") from error

    def inspect(self, source, config):
        self.validate_config(config)
        original = self.native.inspect(source, RPA)
        member = next((entry for entry in original.members if entry.name == DECLARATION), None)
        if member is None or not 0 < member.size <= ACTOR_SOURCE_LIMIT:
            raise GameAssetError("sources", "Sound of Drop actor and window-title source is missing.")
        raw = BytesIO()
        self.native.read_member(source, original, member.key, raw, RPA)
        metadata = self.stable_metadata(raw.getvalue())
        added = len(prefix(metadata))
        members = tuple(ArchiveMember(m.key, m.name, m.size + added if projected(m.name) else m.size)
                        for m in original.members)
        return ArchiveIndex(self.codec_id, members, Snapshot(original, metadata))

    def rebuild(self, source, index, replacements, output, config):
        fresh = self.checked(source, index, config)
        edits = {}
        for key, stream in capture(replacements, len(fresh.members)).items():
            self.cancel.check()
            member = fresh.member(key)
            if aliases(stream, source) or aliases(stream, output):
                raise GameAssetError("stream", "Sound of Drop input and output streams must be distinct.")
            if member.name == DECLARATION:
                extent = length(stream)
                if (not 0 < extent <= ACTOR_SOURCE_LIMIT
                        or self.stable_metadata(self.native.read(stream, 0, extent)) != fresh.state.metadata):
                    raise GameAssetError("speaker_metadata", "Sound of Drop actor definitions must remain byte-identical.")
            elif projected(member.name):
                extent = length(stream)
                if not 0 < extent <= MAX_DOC:
                    raise GameAssetError("limit", "Sound of Drop projected member exceeds bounds.")
                try:
                    metadata, payload = split(self.native.read(stream, 0, extent))
                except FormatError as error:
                    raise GameAssetError("speaker_metadata", "Invalid Sound of Drop projected member.") from error
                if metadata != fresh.state.metadata:
                    raise GameAssetError("speaker_metadata", "Sound of Drop actor metadata differs from source.")
                stream = BytesIO(payload)
            edits[key] = stream
        self.native.rebuild(source, fresh.state.index, edits, output, RPA)
        self.checked(source, index, config)
