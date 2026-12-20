# SPDX-License-Identifier: GPL-3.0-only
"""English window title and message history tooltip in the exact Seven Days archive."""

from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import re

from scriptneko.sdk import ArchiveIndex, Document, FormatError, GameAssetError, Unit

from .seven_days_config_ui import encoding, valid_value
from .seven_days_display_choice import PACKAGE_SOURCE, SevenDaysDisplayChoicePackage, read_native


ID = 'vn_kirikiri:seven-days-en-window-ui'
PACKAGE_ID = 'vn_kirikiri:seven-days-en-window-ui-package'
BOOT, MAIN, HISTORY = 'gsys/first.ks', 'system/MainWindow.tjs', 'gsys/scn/ExtHistoryLayer.ks'
BOOT_CONFIG = {'variant': 'window-title'}
HISTORY_CONFIG = {'variant': 'history-close-hint'}
STOCK_TITLE_SHA = '5b81f2052d0b5dce5328f2bc01a1f04b11d18f2127e8902025fff37cab265c87'
MAIN_STRUCTURE = '55232e1240de25674f00fdc88798a39acdee16bc73107efc035637538bd27f88'
MAX_SCRIPT_BYTES = 512 * 1024
BOOT_PROPERTY = re.compile(r'^[ \t]*@title name="(?P<body>[^"\\\r\n]+)"[ \t]*(?:\r?\n)?$')
REFRESH_PROPERTY = re.compile(r'^[ \t]*var engStr[ \t]*=[ \t]*"(?P<body>[^"\\\r\n]+)";[ \t]*(?:\r?\n)?$')
HISTORY_PROPERTY = re.compile(r'^[ \t]*closeButton\.hint[ \t]*=[ \t]*"(?P<body>[^"\\\r\n]+)";[ \t]*(?:\r?\n)?$')
FALLBACK = re.compile(r'(?<=orgname = )(?P<value>[^;\r\n]+)(?=;)')
ALIASED_FALLBACK = re.compile(r'\(FBFGetLanguage\(\) == 0 && System\.title == "(?P<title>[^"\\]+)"'
                              r' \? "(?P<stock>[^"\\]+)" : System\.title\)')
FORMATS = {
    'window-title': (15,BOOT_PROPERTY,'a12922fcc54ae0f2410d581cb8bb1c19c41e6fe45675398fd742bfcfb2b1ce42'),
    'history-close-hint': (2814,HISTORY_PROPERTY,'357f430ef2ddde268f82f8fcd8e5401af6291439c838324d82e0e36b9812c892'),
}
REFRESH_ROW, FALLBACK_ROW = 4831, 2129


def value_matches(text):
    # KAG interprets leading ampersands and percent signs in attribute values.
    return valid_value(text, ()) and not any(char in text for char in '&%;')


def decode(raw):
    if type(raw) is not bytes or len(raw) > MAX_SCRIPT_BYTES or not raw.startswith(b'\xff\xfe'):
        raise FormatError('window_ui','Expected a bounded UTF-16LE Seven Days script')
    try:
        return raw[2:].decode('utf-16-le').splitlines(keepends=True)
    except UnicodeError as error:
        raise FormatError('window_ui','Invalid Seven Days script encoding') from error


def replace_span(row, match, name, value):
    start,end = match.span(name)
    return row[:start]+value+row[end:]


def match_display(lines, index, pattern):
    match = pattern.fullmatch(lines[index]) if index < len(lines) else None
    if match is None or not value_matches(match['body']):
        raise FormatError('window_ui', 'Seven Days display field or native value has an unverified layout')
    return match


def masked(raw, row, pattern, pin):
    lines = decode(raw)
    match = match_display(lines,row,pattern)
    baseline = list(lines)
    baseline[row] = replace_span(baseline[row],match,'body','')
    if sha256(encoding(baseline)).hexdigest() != pin:
        raise FormatError('window_ui', 'Seven Days script contains changes outside its display field')
    return lines,match


class SevenDaysWindowUi:
    api_version = 1
    version = '1.0.0'
    format_id = ID

    def validate_config(self, config):
        if (not isinstance(config,Mapping) or set(config) != {'variant'}
                or type(config['variant']) is not str or config['variant'] not in FORMATS):
            raise FormatError('config','Select an exact Seven Days display field')

    def parse(self, raw, config):
        self.validate_config(config)
        key = config['variant']
        _,match = masked(raw,*FORMATS[key])
        return Document(self.format_id,raw,(Unit(key,match['body']),),None)

    def render(self, document, translations, config):
        if type(document) is not Document or not isinstance(translations,Mapping):
            raise FormatError('snapshot','Use an inspected Seven Days display field')
        checked = self.parse(document.raw,config)
        if checked != document or document.state is not None:
            raise FormatError('snapshot','Seven Days display field changed before rendering')
        key = config['variant']
        changes = dict(translations)
        if not changes:
            return checked.raw
        if changes.keys() != {key} or not value_matches(changes[key]):
            raise FormatError('window_ui','Seven Days display text cannot contain native script delimiters')
        row,_,_ = FORMATS[key]
        lines,match = masked(checked.raw,*FORMATS[key])
        lines[row] = replace_span(lines[row],match,'body',changes[key])
        return encoding(lines)


def main_lines(raw):
    lines = decode(raw)
    native = match_display(lines,REFRESH_ROW,REFRESH_PROPERTY)
    title = native['body']
    fallback = FALLBACK.search(lines[FALLBACK_ROW])
    if fallback is None:
        raise FormatError('window_ui','Seven Days bookmark suggestion is missing')
    expression = fallback['value']
    canonical = list(lines)
    canonical[REFRESH_ROW] = replace_span(lines[REFRESH_ROW],native,'body','')
    canonical[FALLBACK_ROW] = replace_span(lines[FALLBACK_ROW],fallback,'value','System.title')
    if sha256(encoding(canonical)).hexdigest() != MAIN_STRUCTURE:
        raise FormatError('window_ui','Seven Days refresh script contains changes outside its title and bookmark suggestion')
    if expression == 'System.title':
        stock = title
    else:
        alias = ALIASED_FALLBACK.fullmatch(expression)
        if alias is None or alias['title'] != title or alias['stock'] == title:
            raise FormatError('window_ui','Seven Days bookmark suggestion no longer preserves the original title')
        stock = alias['stock']
    if sha256(stock.encode('utf-8')).hexdigest() != STOCK_TITLE_SHA:
        raise FormatError('window_ui','Seven Days original English title does not match its verified source')
    return lines,native,fallback,stock


def render_companion(raw, title):
    lines,current,fallback,stock = main_lines(raw)
    if title == current['body']:
        return raw
    expression = 'System.title'
    if title != stock:
        expression = f'(FBFGetLanguage() == 0 && System.title == "{title}" ? "{stock}" : System.title)'
    lines[REFRESH_ROW] = replace_span(lines[REFRESH_ROW],current,'body',title)
    lines[FALLBACK_ROW] = replace_span(lines[FALLBACK_ROW],fallback,'value',expression)
    output = encoding(lines)
    main_lines(output)
    return output


@dataclass(frozen=True)
class WindowSnapshot:
    baseline: ArchiveIndex
    boot_key: str
    main_key: str
    boot: bytes
    main: bytes


class SevenDaysWindowUiPackage:
    api_version = 2
    batch_read_api_version = 1
    codec_id = PACKAGE_ID
    version = '1.0.0'
    can_write = True

    def __init__(self):
        self.baseline = SevenDaysDisplayChoicePackage()

    def validate_config(self, config):
        self.baseline.validate_config(config)

    def validate_context(self, config, *, context):
        self.baseline.validate_context(config,context=context)

    def inspect(self, sources, config, *, context):
        base = self.baseline.inspect(sources,config,context=context)
        members = {member.name:member for member in base.members if member.name in {BOOT,MAIN}}
        if set(members) != {BOOT,MAIN}:
            raise GameAssetError('window_ui','Seven Days package is missing a bound title source')
        archive, native = self.baseline.archive, base.state.native
        boot = read_native(archive,sources[PACKAGE_SOURCE],native,members[BOOT],config,MAX_SCRIPT_BYTES)
        main = read_native(archive,sources[PACKAGE_SOURCE],native,members[MAIN],config,MAX_SCRIPT_BYTES)
        initial = SevenDaysWindowUi().parse(boot,BOOT_CONFIG).units[0].source
        _, refreshed, _, _ = main_lines(main)
        if initial != refreshed['body']:
            raise GameAssetError('window_ui','Seven Days initial and refreshed English window titles disagree')
        state = WindowSnapshot(base,members[BOOT].key,members[MAIN].key,boot,main)
        public = tuple(member for member in base.members if member.name != MAIN)
        return ArchiveIndex(self.codec_id,public,state)

    def checked(self, sources, index, config, context):
        current = self.inspect(sources,config,context=context)
        if (type(index) is not ArchiveIndex or type(index.state) is not WindowSnapshot or index != current
                or index.state != current.state or index.state.baseline.state != current.state.baseline.state):
            raise GameAssetError('conflict','Seven Days title package changed')
        return current.state

    def read_member(self, sources, index, member_key, output, config, *, context):
        state = self.checked(sources,index,config,context)
        index.member(member_key)
        self.baseline.read_member(sources,state.baseline,member_key,output,config,context=context)

    def read_members(self, sources, index, member_keys, open_output, config, *, context):
        state = self.checked(sources,index,config,context)
        for key in member_keys:
            index.member(key)
        self.baseline.read_members(sources,state.baseline,member_keys,open_output,config,context=context)

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        state = self.checked(sources,index,config,context)
        for key in replacements:
            index.member(key)
        native = dict(replacements)
        if state.boot_key in native:
            stream = native[state.boot_key]
            stream.seek(0)
            content = stream.read(MAX_SCRIPT_BYTES+1)
            change = SevenDaysWindowUi().parse(content,BOOT_CONFIG).units[0].source
            native[state.boot_key] = BytesIO(content)
            companion = render_companion(state.main,change)
            if companion != state.main:
                native[state.main_key] = BytesIO(companion)
        self.baseline.rebuild(sources,state.baseline,native,outputs,config,context=context)
