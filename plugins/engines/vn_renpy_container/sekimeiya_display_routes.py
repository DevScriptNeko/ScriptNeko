# SPDX-License-Identifier: GPL-3.0-only
"""Expose authored track labels and compose them with the Sekimeiya screen editor."""

from collections.abc import Mapping
from dataclasses import dataclass, replace
from hashlib import sha256
from io import BytesIO

from scriptneko.sdk import ArchiveIndex, Cancellation, Document, FormatError, GameAssetError, Unit
from .archive import aliases, length
from .compiled import _frame
from .compiled_editable import targets
from .compiled_graph import parse_graph
from .compiled_ui import CompiledDisplayText
from .sekimeiya_caption_projection import SekimeiyaChoiceArchive, STOCK_LENGTH

from . import sekimeiya_music_display as music


FORMAT = 'vn_renpy_container:sekimeiya-music-display-names'
ARCHIVE = 'vn_renpy_container:sekimeiya-localized-display-rpa'
TRACK_CONFIG = {'variant': 'sekimeiya-ordinal-music-display-v1'}
SCREEN_CONFIG = {'variant': music.DIALECT, 'projection': 'ui-only', 'exclude_keys': ()}
LIMIT = 512 * 1024
STOCK_SCREEN = 14834425, 24406, '41f607d947bf2ddb2510a5cebfa439b0317777970ef88f1cbb1007eaae0c5d5e'
STOCK_SETUP = '1722a6ba46a90840233c477dd0460b755792956a0b3813fd8a79f2fb36c98dff'


@dataclass(frozen=True)
class ArchiveState:
    parent: ArchiveIndex
    editor_view: bytes | None


def track_key(ordinal):
    return f'track-{ordinal + 1:02d}'


def fields(document):
    return {unit.key: unit.source for unit in document.units}


class SekimeiyaMusicLabels:
    api_version = 1
    version = '1.0.0'
    format_id = FORMAT

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or config != TRACK_CONFIG:
            raise FormatError('config', 'Select the exact ordinal music display labels')

    def parse(self, raw, config):
        self.validate_config(config)
        try:
            _, _, _, names, translated = music.inspect_setup(raw)
        except (TypeError, ValueError, SyntaxError, RecursionError) as error:
            raise FormatError('source_fingerprint', 'The authored music label table differs') from error
        units = tuple(Unit(key=track_key(index), source=translated.get(name, name), order=index)
                      for name, index in names.items())
        return Document(FORMAT, raw, units, None)

    def render(self, document, translations, config):
        if self.parse(document.raw, config) != document:
            raise FormatError('snapshot', 'The exact music label snapshot changed')
        selected = targets(translations, set(fields(document)))
        if all(unit.source == selected.get(unit.key, unit.source) for unit in document.units):
            return document.raw
        frame, slots, original, names, _ = music.inspect_setup(document.raw)
        changes = {name: selected.get(unit.key, unit.source)
                   for name, unit in zip(names, document.units, strict=True)
                   if selected.get(unit.key, unit.source) != name}
        if not all(music.valid_title(value) for value in changes.values()):
            raise FormatError('control', 'Use plain display titles of up to 180 characters')
        output = music.native_write(frame, slots, {36: music.render_program(original, names, changes)})
        expected = fields(document) | dict(selected)
        if fields(self.parse(output, config)) != expected:
            raise FormatError('verification', 'Music labels differ after native readback')
        return output

    def validate_native_replacement(self, candidate, canonical, config):
        self.validate_config(config)
        if type(candidate) is not bytes or candidate != canonical:
            raise FormatError('document_integrity', 'Use the canonical native music label output')


def transform_screen(raw, expected):
    screen_frame = _frame(raw, music.DIALECT)
    graph = parse_graph(screen_frame.payload, Cancellation(), symbolic_items=True, ascii_int=True)
    slots = {index: graph.nodes[index] for index in music.DISPLAY_SCREENS}
    if any(node.kind != 'unicode' or node.value != music.DISPLAY_SCREENS[index][expected]
           for index, node in slots.items()):
        raise GameAssetError('screen', 'An exact music room display call changed')
    return music.native_write(screen_frame, slots, {i: music.DISPLAY_SCREENS[i][1 - expected] for i in slots})


def screen_with_tracks(stock, proposed):
    """Graft the dynamic name calls onto the exact stock or canonically edited screen."""
    music.checked_frame(stock, music.SCREENS)
    codec = CompiledDisplayText()
    before = codec.parse(stock, SCREEN_CONFIG)
    after = codec.parse(proposed, SCREEN_CONFIG)
    if fields(before).keys() != fields(after).keys() or codec.render(before, fields(after), SCREEN_CONFIG) != proposed:
        raise GameAssetError('screen', 'Only canonical music room screen edits can be combined with music titles')
    output = transform_screen(proposed, 0)
    if fields(codec.parse(output, SCREEN_CONFIG)) != fields(after):
        raise GameAssetError('screen', 'Previously edited music room labels differ after composition')
    return output


def screen_editor_view(stock, native):
    stripped = transform_screen(native, 1)
    if _frame(stripped,music.DIALECT) == _frame(stock,music.DIALECT):
        stripped = stock
    if screen_with_tracks(stock,stripped) != native:
        raise GameAssetError('screen', 'Expected an exact readable localized music room screen')
    return stripped


class SekimeiyaDisplayArchive:
    api_version = 1
    version = '1.0.0'
    codec_id = ARCHIVE
    can_write = True

    def __init__(self, cancellation=None):
        self.parent = SekimeiyaChoiceArchive(cancellation)

    def validate_config(self, config):
        self.parent.validate_config(config)

    def inspect(self, source, config):
        parent = self.parent.inspect(source, config)
        editor_view = None
        members = parent.members
        if length(source) != STOCK_LENGTH:
            setup, = (entry for entry in members if entry.name == music.SETUP)
            program = self.member_data(source, parent, setup.key, config)
            if sha256(program).hexdigest() != STOCK_SETUP:
                _, _, _, _, localized = music.inspect_setup(program)
                if not localized:
                    raise GameAssetError('screen', 'The exact music setup differs without declared display titles')
                screen, = (entry for entry in members if entry.name == music.SCREENS)
                raw = self.member_data(source,parent,screen.key,config)
                offset, size, pin = STOCK_SCREEN
                stock = self.parent.native.read(source,offset,size)
                if sha256(stock).hexdigest() != pin:
                    raise GameAssetError('screen', 'The native archive has lost the original music room screen')
                editor_view = screen_editor_view(stock,raw)
                members = tuple(replace(row,size=len(editor_view)) if row is screen else row for row in members)
        return ArchiveIndex(ARCHIVE, members, ArchiveState(parent,editor_view))

    def parent_index(self, index):
        if type(index) is not ArchiveIndex or index.codec_id != ARCHIVE or type(index.state) is not ArchiveState:
            raise GameAssetError('index', 'Expected the bounded Sekimeiya display archive snapshot')
        return index.state.parent

    def read_member(self, source, index, key, output, config):
        parent = self.parent_index(index)
        if index.member(key).name == music.SCREENS and length(source) != STOCK_LENGTH:
            fresh = self.inspect(source,config)
            if fresh != index or fresh.state.editor_view != index.state.editor_view:
                raise GameAssetError('snapshot', 'The music room screen differs from its archive snapshot')
            if fresh.state.editor_view is not None:
                self.parent.native.output(source,output)
                self.parent.native.write(output,fresh.state.editor_view)
                return
        return self.parent.read_member(source, parent, key, output, config)

    def member_data(self, source, parent, key, config):
        stream = BytesIO()
        self.parent.read_member(source, parent, key, stream, config)
        return stream.getvalue()

    @staticmethod
    def read_replacement(stream, source, output):
        if aliases(stream, source) or aliases(stream, output):
            raise GameAssetError('stream', 'The display replacement must be independent')
        stream.seek(0)
        raw = stream.read(LIMIT + 1)
        if type(raw) is not bytes or len(raw) > LIMIT:
            raise GameAssetError('limit', 'The display replacement exceeds its supported size')
        return raw

    def rebuild(self, source, index, replacements, output, config):
        parent = self.parent_index(index)
        if not isinstance(replacements, Mapping) or len(replacements) > len(index.members):
            raise GameAssetError('mapping', 'Expected bounded native display archive replacements')
        setup, = (entry for entry in index.members if entry.name == music.SETUP)
        incoming = replacements.get(setup.key)
        if incoming is None:
            return self.parent.rebuild(source, parent, replacements, output, config)
        native = self.member_data(source, parent, setup.key, config)
        reviewed = self.read_replacement(incoming, source, output)
        editor = SekimeiyaMusicLabels()
        old = editor.parse(native, TRACK_CONFIG)
        new = editor.parse(reviewed, TRACK_CONFIG)
        if editor.render(old, fields(new), TRACK_CONFIG) != reviewed:
            raise GameAssetError('archive', 'The music label replacement is not the canonical editor output')
        if reviewed == native:
            return self.parent.rebuild(source, parent, replacements, output, config)
        screen, = (entry for entry in index.members if entry.name == music.SCREENS)
        stock_screen = self.member_data(source, parent, screen.key, config)
        incoming_screen = replacements.get(screen.key)
        candidate = stock_screen if incoming_screen is None else self.read_replacement(incoming_screen, source, output)
        native_replacements = dict(replacements)
        native_replacements[screen.key] = BytesIO(screen_with_tracks(stock_screen, candidate))
        return self.parent.rebuild(source, parent, native_replacements, output, config)
