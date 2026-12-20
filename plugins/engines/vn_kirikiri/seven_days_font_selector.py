# SPDX-License-Identifier: GPL-3.0-only
"""Project two English selector strings without changing the native font face or layout."""

from collections.abc import Mapping
from contextlib import contextmanager
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
import re

from scriptneko.sdk import ArchiveIndex, Document, FormatError, GameAssetError, Unit
from .seven_days_window_ui import (
    BOOT, BOOT_CONFIG, MAIN, MAX_SCRIPT_BYTES, PACKAGE_SOURCE,
    SevenDaysWindowUi, SevenDaysWindowUiPackage, WindowSnapshot,
    decode, encoding, main_lines, read_native, render_companion, value_matches,
)


ID = 'vn_kirikiri:seven-days-en-font-selector'
PACKAGE_ID = 'vn_kirikiri:seven-days-en-font-selector-package'
CONFIG = {'variant': 'font-selector'}
FIELDS = (
    ('font-selector-title', 3136, r'(?<=doUserSelect\(flags, )',
     '2c9bc7a2bbdacaa551e502f97a83c67490fba3f0478c63e4ca8f300f90113da1'),
    ('font-selector-prompt', 3137, r'(?<=\t\t\t)',
     '92ad8bbeecd345fa14e8ae65bbc28811b52eae413ad5768b44f1ac2e7ca7dd22'),
)
LITERAL = r'"(?P<stock>[^"\\\r\n]+)"'
DISPLAY_EXPRESSION = r'\(FBFGetLanguage\(\) == 0 \? "(?P<display>[^"\\\r\n]+)" : '+LITERAL+r'\)'


def font_fields(raw):
    """Return the same MainWindow with both selector arguments in their stock form."""
    lines = decode(raw)
    values = {}
    for key, row, prefix, pin in FIELDS:
        if row >= len(lines):
            raise FormatError('font_selector', 'Seven Days selector is missing a verified display field')
        match = re.search(prefix+DISPLAY_EXPRESSION+r'(?=,)', lines[row])
        if match is None:
            match = re.search(prefix+LITERAL+r'(?=,)', lines[row])
        if match is None or sha256(match['stock'].encode()).hexdigest() != pin:
            raise FormatError('font_selector', 'Seven Days selector fallback differs from the exact installed edition')
        stock = match['stock']
        display = match.groupdict().get('display')
        if display is not None and (display == stock or not value_matches(display)):
            raise FormatError('font_selector', 'Seven Days selector contains an invalid English display value')
        start, end = match.span()
        lines[row] = lines[row][:start]+f'"{stock}"'+lines[row][end:]
        values[key] = (row, start, stock, display)
    normalized = encoding(lines)
    main_lines(normalized)
    return normalized, values


def write_fields(normalized, values, changes):
    lines = decode(normalized)
    for key, (row, start, stock, display) in values.items():
        target = changes.get(key, display)
        if target is None or target == stock:
            continue
        expression = f'(FBFGetLanguage() == 0 ? "{target}" : "{stock}")'
        end = start+len(stock)+2
        lines[row] = lines[row][:start]+expression+lines[row][end:]
    return encoding(lines)


def project_selector(raw):
    normalized, values = font_fields(raw)
    _, _, _, stock_title = main_lines(normalized)
    return write_fields(render_companion(normalized, stock_title), values, {})


class SevenDaysFontSelector:
    api_version = 1
    version = '1.0.0'
    format_id = ID

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            raise FormatError('config', 'Select the exact Seven Days font selector fields')

    def parse(self, raw, config):
        self.validate_config(config)
        if project_selector(raw) != raw:
            raise FormatError('font_selector', 'Edit the paired window title through its own document')
        _, values = font_fields(raw)
        return Document(self.format_id, raw, tuple(
            Unit(key, display or stock, order=order)
            for order, (key, (_, _, stock, display)) in enumerate(values.items())
        ), None)

    def render(self, document, translations, config):
        if (type(document) is not Document or document.state is not None
                or self.parse(document.raw, config) != document or not isinstance(translations, Mapping)):
            raise FormatError('snapshot', 'Use an inspected Seven Days font selector')
        normalized, values = font_fields(document.raw)
        if translations.keys()-values.keys() or not all(value_matches(value) for value in translations.values()):
            raise FormatError('font_selector', 'Seven Days selector labels require bounded literal text')
        return write_fields(normalized, values, translations)


class SevenDaysFontSelectorPackage(SevenDaysWindowUiPackage):
    codec_id = PACKAGE_ID

    def inspect(self, sources, config, *, context):
        self.validate_context(config, context=context)
        if context.source_locale != 'en':
            raise GameAssetError('font_selector', 'This Seven Days font selector is for the English source edition')
        base = self.baseline.inspect(sources, config, context=context)
        members = {member.name: member for member in base.members if member.name in {BOOT, MAIN}}
        if set(members) != {BOOT, MAIN}:
            raise GameAssetError('font_selector', 'Seven Days package is missing a bound window script')
        native = base.state.native
        boot, main = (read_native(self.baseline.archive, sources[PACKAGE_SOURCE], native, members[name],
                                  config, MAX_SCRIPT_BYTES) for name in (BOOT, MAIN))
        normalized, _ = font_fields(main)
        initial = SevenDaysWindowUi().parse(boot, BOOT_CONFIG).units[0].source
        _, refreshed, _, _ = main_lines(normalized)
        if initial != refreshed['body']:
            raise GameAssetError('window_ui', 'Seven Days initial and refreshed English window titles disagree')
        projected_size = len(project_selector(main))
        public = tuple(replace(member, size=projected_size) if member.name == MAIN else member
                       for member in base.members)
        return ArchiveIndex(self.codec_id, public,
                            WindowSnapshot(base, members[BOOT].key, members[MAIN].key, boot, main))

    def read_member(self, sources, index, member_key, output, config, *, context):
        @contextmanager
        def single(_key):
            yield output

        self.read_members(sources, index, (member_key,), single, config, context=context)

    def read_members(self, sources, index, member_keys, open_output, config, *, context):
        state = self.checked(sources, index, config, context)
        for key in member_keys:
            index.member(key)

        @contextmanager
        def project(key):
            with open_output(key) as target:
                if key != state.main_key:
                    yield target
                    return
                with BytesIO() as buffer:
                    yield buffer
                    if buffer.getvalue() != state.main:
                        raise GameAssetError('conflict', 'Seven Days selector changed during the native read')
                target.write(project_selector(state.main))

        self.baseline.read_members(sources, state.baseline, member_keys, project, config, context=context)

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        state = self.checked(sources, index, config, context)
        for key in replacements:
            index.member(key)
        native = dict(replacements)
        normalized, values = font_fields(state.main)
        if state.main_key in native:
            stream = native[state.main_key]
            stream.seek(0)
            incoming, values = font_fields(stream.read(MAX_SCRIPT_BYTES+1))
            _, _, _, stock_title = main_lines(normalized)
            if incoming != render_companion(normalized, stock_title):
                raise GameAssetError('font_selector', 'Edit the paired window title through its own document')
        if state.boot_key in native:
            stream = native[state.boot_key]
            stream.seek(0)
            content = stream.read(MAX_SCRIPT_BYTES+1)
            title = SevenDaysWindowUi().parse(content, BOOT_CONFIG).units[0].source
            native[state.boot_key] = BytesIO(content)
            normalized = render_companion(normalized, title)
        if state.main_key in native or state.boot_key in native:
            # Title edits do not change either selector line or their within-line offsets.
            native.pop(state.main_key, None)
            merged = write_fields(normalized, values, {})
            if merged != state.main:
                native[state.main_key] = BytesIO(merged)
        self.baseline.rebuild(sources, state.baseline, native, outputs, config, context=context)
