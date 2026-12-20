# SPDX-License-Identifier: GPL-3.0-only
"""Exact native narrator display-name projection for Love, Money, Rock'n'Roll."""
from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass, replace
from hashlib import sha256
from io import BytesIO
from itertools import groupby
import re
from struct import pack, unpack_from
from xml.etree import ElementTree

from scriptneko.sdk import ArchiveIndex, ArchiveMember, Document, FormatError, GameAssetError

from .archive import _aliases, _size
from .freeze import mapping
from .love_money_package import LOCALIZATION, SCENARIO, LoveMoneyPackage
from .love_money_text import MAX_ROWS, OBJECT_LIMIT, parse as parse_story, project, render_native, unpack
from .love_money_ui_archive import LoveMoneyUIArchive
from .love_money_ui_text import VARIANT as UI_VARIANT
from .simple_textasset import decode
from .snapshot import same


FORMAT = 'vn_unity_container:love-money-en-native-narrators'
ARCHIVE = 'vn_unity_container:love-money-named-story-ui'
VARIANT = 'love-money-unity6-en-native-narrators-v1'
UI_FILE = LOCALIZATION.rpartition('/')[0] + '/c3fa78fbf64200306e30a9a20a1772ca.bundle'
NAMES = 'game/textbox/narratorsNames.xml'
NAMES_SHA = '39c9fffb666a417c3f1d130a140e93ad6c79d9fce48fa69d626e0bd864638561'
HEADER = b'SN-LMRR-NAMED-1\0'
MAX_NAMES = 32 * 1024
EXPECTED_NAMES = 102
ROLE_ID = re.compile(r'[A-Za-z_][A-Za-z_0-9]{0,31}')


def fail(code, message):
    raise GameAssetError(code, message)


def checked_names(raw, *, require_exact=True, locale="en"):
    if not 8 <= len(raw) <= MAX_NAMES or require_exact and sha256(raw).hexdigest() != NAMES_SHA:
        raise FormatError('snapshot', 'Unexpected native narrator-name table')
    xml = decode(raw).text
    if re.search(r'<!DOCTYPE|<!ENTITY', xml, re.I):
        raise FormatError('xml', 'Native narrator table cannot declare entities')
    try:
        root = ElementTree.fromstring(xml)
    except ElementTree.ParseError as exc:
        raise FormatError('xml', 'Invalid native narrator names XML') from exc
    if root.tag != 'translation' or root.attrib or root.findall("./lang[@name='en']"):
        raise FormatError('xml', 'Unexpected English fallback narrator labels')
    names = {}
    rows = root.findall('string' if locale == 'en' else f"./lang[@name='{locale}']/string")
    for row in rows:
        role, label = row.get('name', ''), row.text
        if (set(row.attrib) != {'name'} or len(row) or not ROLE_ID.fullmatch(role) or role in names
                or type(label) is not str or not 1 <= len(label) <= 128 or not label.strip()
                or any(ord(c) < 32 or ord(c) == 127 for c in label)):
            raise FormatError('xml', 'Unexpected native narrator label entry')
        names[role] = label
    if len(names) != EXPECTED_NAMES:
        raise FormatError('xml', 'Native English narrator labels are incomplete')
    counts = Counter(name.casefold() for name in names.values())
    display = {role: name if counts[name.casefold()] == 1 else f'{name} [{role}]' for role, name in names.items()}
    if len(set(label.casefold() for label in display.values())) != len(names):
        raise FormatError('identity', 'Native narrator labels remain ambiguous')
    return display


def envelope(names, raw):
    return HEADER + pack('<I', len(names)) + names + raw


def split(raw):
    begin = len(HEADER) + 4
    if type(raw) is not bytes or len(raw) <= begin or not raw.startswith(HEADER):
        raise FormatError('variant', 'Expected the native narrator projection envelope')
    n, = unpack_from('<I', raw, len(HEADER))
    delim = begin + n
    if not 8 <= n <= MAX_NAMES or not 1 <= len(raw) - delim <= 3 * OBJECT_LIMIT:
        raise FormatError('bounds', 'Native narrator projection exceeds its envelope')
    return raw[begin:delim], raw[delim:]


def parse_named(raw, *, format_id=FORMAT, locale="en"):
    names, inner = split(raw)
    display = checked_names(names, locale=locale)
    native = parse_story(inner)
    try:
        units = tuple(replace(unit, speaker=display[unit.speaker]) if unit.speaker is not None else unit
                      for unit in native.units)
    except KeyError as exc:
        raise FormatError('identity', 'Scenario narrator does not have an authored English label') from exc
    return Document(format_id, raw, units, (names, inner))


class LoveMoneyNamedText:
    api_version = 1
    format_id = FORMAT
    variant = VARIANT
    locale = "en"
    version = '1.0.0'

    def validate_config(self, config):
        if dict(config) != {'variant': self.variant}:
            raise FormatError('config', 'Select the exact native English narrator projection')

    def parse(self, raw, config):
        self.validate_config(config)
        return parse_named(raw, format_id=self.format_id, locale=self.locale)

    def render(self, document, translations, config):
        self.validate_config(config)
        fresh = self.parse(document.raw, config)
        if not same(document, fresh):
            raise FormatError('snapshot', 'Projected narrator document changed')
        names, inner = fresh.state
        localized, scenario = unpack(inner)
        rebuilt = render_native(parse_story(inner), mapping(translations, MAX_ROWS))
        return envelope(names, project(rebuilt, scenario))


@dataclass(frozen=True)
class MajorIndex:
    story: ArchiveIndex
    ui: ArchiveIndex
    names: bytes


class LoveMoneyNamedPackage:
    api_version = 2
    batch_read_api_version = 1
    codec_id = ARCHIVE
    variant = VARIANT
    locale = "en"
    version = '1.0.0'
    can_write = True
    ui_config = {'variant': UI_VARIANT}

    def __init__(self, cancellation=None):
        self.story = LoveMoneyPackage(cancellation)
        self.ui = LoveMoneyUIArchive(cancellation)

    def validate_context(self, config, *, context):
        if dict(config) != {'variant': self.variant}:
            fail('config', 'Select the exact native English narrator package')
        self.story.validate_context(self.story.config, context=context)

    @staticmethod
    def streams(sources):
        streams = mapping(sources, 3)
        if (set(streams) != {LOCALIZATION, SCENARIO, UI_FILE}
                or _aliases(streams[UI_FILE], streams[LOCALIZATION]) or _aliases(streams[UI_FILE], streams[SCENARIO])):
            fail('sources', 'Select the two native scenario bundles and the native UI bundle')
        story = LoveMoneyPackage.streams({name: streams[name] for name in (LOCALIZATION, SCENARIO)})
        return story, streams[UI_FILE]

    def indexed(self, story, ui):
        opened = self.story.opened(story)
        story_index = self.story.index(opened)
        ui_opened = self.ui._open(self.ui._capture(ui))
        ui_index = ui_opened[0]
        actor = next((m for m in ui_index.members if m.name == NAMES), None)
        if actor is None:
            fail('sources', 'The native narrator name table is missing')
        inner = ui_index.state.inner_index
        obj = inner.member(actor.key)
        names = self.ui.inner.read(ui_opened[1], inner.state.data_offset + obj.state.relative_offset, obj.size)
        checked_names(names, locale=self.locale)
        projection = tuple(ArchiveMember('story-' + m.key, 'story/' + m.name,
                                         m.size + len(HEADER) + 4 + len(names), m.key) for m in story_index.members)
        projection += tuple(ArchiveMember('ui-' + m.key, 'ui/' + m.name, m.size, m.key)
                            for m in ui_index.members if m.name != NAMES)
        return ArchiveIndex(self.codec_id, projection, MajorIndex(story_index, ui_index, names))

    def inspect(self, sources, config, *, context):
        self.validate_context(config, context=context)
        return self.indexed(*self.streams(sources))

    def current(self, sources, index, config, context):
        self.validate_context(config, context=context)
        story, ui = self.streams(sources)
        fresh = self.indexed(story, ui)
        if not same(fresh, index):
            fail('snapshot', 'Native named story/UI package changed')
        return fresh, story, ui

    def read_members(self, sources, index, keys, open_output, config, *, context):
        fresh, story, ui = self.current(sources, index, config, context)
        if type(keys) is not tuple or len(keys) != len(set(keys)) or len(keys) > len(fresh.members):
            fail('contract', 'Expected distinct bounded native story/UI member identities')
        plan = tuple(fresh.member(key) for key in keys)

        @contextmanager
        def story_output(key):
            with open_output('story-' + key) as out:
                if any(_aliases(out, stream) for stream in (*story.values(), ui)):
                    fail('stream', 'Native named story output aliases an input')
                prefix = HEADER + pack('<I', len(fresh.state.names)) + fresh.state.names
                if out.write(prefix) != len(prefix):
                    fail('stream', 'Native named story output stopped early')
                yield out

        @contextmanager
        def ui_output(key):
            with open_output('ui-' + key) as out:
                if any(_aliases(out, stream) for stream in (*story.values(), ui)):
                    fail('stream', 'Native named UI output aliases an input')
                yield out

        for is_story, rows in groupby(plan, key=lambda m: m.key.startswith('story-')):
            group = tuple(m.state for m in rows)
            if is_story:
                self.story.read_members(story, fresh.state.story, group, story_output, self.story.config, context=context)
            else:
                self.ui.read_members(ui, fresh.state.ui, group, ui_output, self.ui_config)

    def read_member(self, sources, index, key, output, config, *, context):
        @contextmanager
        def one(_key):
            yield output
        self.read_members(sources, index, (key,), one, config, context=context)

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        fresh, story, ui = self.current(sources, index, config, context)
        out_story, out_ui = self.streams(outputs)
        native_story, native_ui = {}, {}
        for key, stream in mapping(replacements, len(fresh.members)).items():
            member = fresh.member(key)
            if any(_aliases(stream, reference) for reference in (*story.values(), *out_story.values(), ui, out_ui)):
                fail('stream', 'Native story/UI replacement aliases another stream')
            if key.startswith('story-'):
                size = _size(stream)
                if not 1 <= size <= 3 * OBJECT_LIMIT:
                    fail('limit', 'Native named story replacement exceeds its byte budget')
                names, payload = split(self.story.archive.bundle._read(stream, 0, size))
                if names != fresh.state.names:
                    fail('metadata', 'Native named story edit changed the read-only names')
                native_story[member.state] = BytesIO(payload)
            else:
                native_ui[member.state] = stream
        self.story.rebuild(story, fresh.state.story, native_story, out_story, self.story.config, context=context)
        self.ui.rebuild(ui, fresh.state.ui, native_ui, out_ui, self.ui_config)
