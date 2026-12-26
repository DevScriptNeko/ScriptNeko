# SPDX-License-Identifier: GPL-3.0-only
"""Static UTF-16LE KAG pages with source-defined speaker macros and fixed controls."""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import re

from scriptneko.sdk import Document, FormatError, Unit

from . import morgana_hint, morgana_names, morgana_questions, morgana_window

VARIANT = 'morgana-plain-v1'
CAPTIONS = 'morgana-centered-v1'
ZH_DISPLAY = 'morgana-zh-display-v1'
DISPLAY = 'morgana-display-v1'
ZH_BOOKMARKS = 'morgana-zh-bookmarks-v1'
BOOKMARKS = 'morgana-bookmarks-v1'
_BOOKMARK_DIALECTS = (ZH_BOOKMARKS, BOOKMARKS)
_DISPLAY_DIALECTS = (ZH_DISPLAY, DISPLAY, *_BOOKMARK_DIALECTS)
_BOOKMARK = re.compile(r'\*[\w-]{1,128}\|(.{1,160})')
_FORMAT = 'vn_kirikiri:kag'
_MAX_BYTES = 8 * 1024**2
_MAX_LINE = 16384
_MAX_CONTROLS = 250000
_MAX_UNITS = 100000
_ID = re.compile(r'[a-z0-9_]{1,48}')
_INVALID = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\u2028\u2029\ufeff]')
_FIELD = r'([^"\\\[\]%&\x60@$\x7b\x7d]{1,512})'
_CAPTION = re.compile(r'\[c text="' + _FIELD + r'"\]')
_TITLE = re.compile(r'\[title name="' + _FIELD + r'"\]')
_HISTORY = re.compile(r'\[hisout txt="' + _FIELD + r'"\]')
_ITALIC_HISTORY = re.compile(_HISTORY.pattern + r' \[i\]' + _HISTORY.pattern + r'\[/i\] ' +
                             _HISTORY.pattern + r'\[hr\]')
_TAG = re.compile(r'''\[[ \t]*(/?[\w！？]+)(?=[\s\]])((?:[^\[\]"'\r\n]|"(?:[^"\\\r\n]|\\.)*"|'(?:[^'\\\r\n]|\\.)*')*)\]''')
_COMMAND = re.compile(r'@([\w！？]+)(?=\s|$)')
_NAME = re.compile(r'\[macro[ \t]+name=(?:"([a-z0-9_]{1,48})"|([a-z0-9_]{1,48}))[ \t]*\]')
_PERSON = re.compile(r'[ \t]+speaker="([a-z0-9_]{1,48})"[ \t]*')
_LITERAL = re.compile(r'''[ \t]+(name|txt)="([\w ?？\u3000’',&-]{1,96})"(?:[ \t]+(?:center|no_newline)=(?:[a-z0-9]+|"[a-z0-9]+"))*[ \t]*''')
_BLOCKS = {'iscript': 'endscript', 'macro': 'endmacro', 'ignore': 'endignore'}
_ENDS = frozenset(_BLOCKS.values())
# These malformed physical lines in the installed editions are immutable.
# Pin the complete line, including whitespace, and its number. No repair or
# partial extraction. One KO history tag, one RU line and 24 ZH image tags.
_OPAQUE = {
    8907: '86e1cea0b15bddde34073ad8c09e9b6bf43d5cbc97afa12cc223d62f4bef17df',
    15526: '598484498ae15b5d32e7d9909d434397747a94724abb3cfcaae8bc70e8368ce2',
    73201: '384845176a98ba63cf75d2bcbe996e5bdc328c3184abb75ad62e52448b9302a6',
    73204: '1b0a25fd16dca00fb3c97f0b9b253caf3c38e922d0a374330411cb59a42b8da9',
    73207: 'f2dba1c6f52d1780ac5d9fffeea9e8c3d264d5afd5d7a86608452738823c5831',
    73227: '72dcebc1d5252956864ce0323b1d188d24f02115180e4240f77ca0e6a19f74c3',
    73230: '98509589e8ea5bb146b91368e23848ae7306e439f0f8768ab12c09e9a3d5588a',
    73233: 'b3d93d6d8a5fbb747a879faa059eaf57bf11faaf42cd34e65143124c864b9ba0',
    73236: '17efc16ab1ca3adbd2ce5f289c222929d8ebaa087fffe7c8655bb8d82df37ab4',
    73239: '627a47c84669e057f94384e0f0f974d40fa328af43806005faab8a0ecd25f7c9',
    73242: '60db4a906f588cf4f428f3d915700b9e97ec524ab037839fe9802455cf7057e3',
    73245: '36907369415553a1214eecbb525ae0c9b9e3414203e6682463dc6bc3182bf2b5',
    73248: 'ecfebed326260bc0beccf5b3873f77bd9d486551912674ee79e7e41516a9e816',
    73251: '3b4f4c3612344e1a58d12ce077c7f32e2878b7712b02ae503fac1db96aa72509',
    73254: 'a6501f42afd0a99ba9c883a591fde72969301905642466892c276715ee56bacc',
    73257: '5d8e78a7a0058d671f80b2fc07c148582ada51f9dc00a4b64431246f7f9a7324',
    73260: 'c637edef0b701196d32df7ec059e7c1646d23eaa06d258382978370331bbc1e8',
    73263: '4ef0496f7a3f6ddaa39259a81427d30a449c80d93f29d01a2079a123248e13bf',
    73312: '7e19c5f53b822dd918cfe12473957f6548994702bf79f737ee792c75c243a395',
    73315: '4e0a0a92545332eafcb2df948eba20401bbc9485236d5ad4f9beb104a30b4153',
    73318: 'fa380718b09808dd4ff61b156bfa34f6908bddbdf7bcaf2d38c11a4f43061472',
    73321: '48a2d840e24c51d4a9255cb3b68233835d84d34028640947d301298db46f8ba3',
    73324: '158d64121eb07a1ae3e02589b39595a106c441511807e2f39b2b2ce6b2da62ec',
    73327: '08cebfc5238080c7221d0a7d0eaa21fe701cd8fa4f30780e77c6b87dedfc2411',
    73330: '853b629b0e62cd61e64d651c411b035967ec446ff9e70caf1d4c486faaebb76f',
    73354: '89130d15002f3083b9ea5191e9ee55d4fd6196870e92489cbb22b35bf142d5f4',
}
_MACRO_OPAQUE = {
    124: 'a34264bcc41687ade48db72ba59bbbb27360cdc2a786f6e668e71f85f55977b0',
    1376: '5a0eab5333a88c3b1234af1cc1053ef3cee0b2b4ba6f458ec7015a4a951eab74',
}
_LAYOUT = frozenset(('w', 'r', 'l', 'wt', 'font', 'resetfont', 'delay', 'wait', 'style',
                     'i', '/i', 'b', '/b', 'big', '/big', 'sm', '/sm', 'gray', '/gray',
                     'huge', '/huge', 'red', '/red', 'hr', 'tab', 'ruby', 'char_popdown_one',
                     'char_setopt', 'playse', 'stopse'))


def _literal_caption(value):
    return bool(value.strip()) and all(c.isprintable() or c in '\xa0\u3000' for c in value)


def _config(config):
    if not isinstance(config, Mapping):
        raise FormatError('config', 'Expected KAG settings')
    pinned = {}
    for key in config:
        if type(key) is not str or key not in ('variant', 'encoding', 'speakers', 'dialect') or key in pinned:
            raise FormatError('config', 'Unexpected KAG option')
        pinned[key] = config[key]
    speakers = pinned.get('speakers')
    if (type(pinned.get('variant')) is not str or pinned['variant'] != VARIANT
            or type(pinned.get('encoding')) is not str or pinned['encoding'] != 'utf-16-le'
            or type(speakers) not in (tuple, list) or len(speakers) > 256):
        raise FormatError('config', 'Expected a pinned UTF-16LE scenario and a bounded speaker list')
    ids = tuple(speakers)
    if any(type(s) is not str or not _ID.fullmatch(s) for s in ids) or tuple(sorted(set(ids))) != ids:
        raise FormatError('config', 'Speaker IDs must be unique, sorted literal macro names')
    if 'dialect' in pinned and (type(pinned['dialect']) is not str
                                or pinned['dialect'] not in (CAPTIONS, morgana_names.DIALECT, *_DISPLAY_DIALECTS)):
        raise FormatError('config', 'Unknown KAG caption dialect')
    if pinned.get('dialect') == morgana_names.DIALECT:
        if not ids:
            raise FormatError('config', 'Expected the original speaker definitions')
        return ids, False, morgana_names.DIALECT
    return ids, 'dialect' in pinned, pinned.get('dialect') if pinned.get('dialect') in _DISPLAY_DIALECTS else None


def validate_config(config):
    _config(config)


def _decode(raw):
    if type(raw) is not bytes or len(raw) > _MAX_BYTES:
        raise FormatError('limit', 'Expected at most 8 MiB of scenario bytes')
    if not raw.startswith(b'\xff\xfe'):
        raise FormatError('encoding', 'The scenario requires a UTF-16LE byte order mark')
    try:
        text = raw[2:].decode('utf-16-le')
    except UnicodeError as exc:
        raise FormatError('encoding', 'Malformed UTF-16LE scenario') from exc
    if max(text.count('\n'), text.count('\r')) > 250000:
        raise FormatError('limit', 'Scenario exceeds line budget')
    if _INVALID.search(text):
        raise FormatError('syntax', 'Unexpected control character in scenario')
    return text


# Pin every code point outside quoted main-menu descriptions, including
# control attributes and commented lines. A NUL sentinel cannot occur in
# decoded KAG text. The same template must match again after export.
_HINT = re.compile(r'^[ \t]*\[button[ \t][^\r\n\]]{1,2048}?[ \t]hint="([^"\r\n]{1,256})"', re.M)
_HINT_PATHS = {
    '0fea157608d96fa1a194193756faa0f698cfc2c09aed02122edbd330e5f4e1b2': 'scenario/title.ks',
    '12a9f87f7e5b36749a4796545ec8bdcebad4b33e2605094eeb79b7958189a649': 'scenario/title.ks',
    '15277fca1ba4f2ce04244971a94613ac03ee821503717141d12304f9071bfc06': 'scenario/title.ks',
    '1dcb81c1d8042a683b91ae467936e772433b98955153141a77f2778b1cee7fe6': 'scenario/titletadahoro.ks',
    '2373749ca8bc8e0e1d3461ae23a3964671d9220cc3f2a8056802618e9a514edd': 'scenario/title.ks',
    '4d4a8f5a7ff38c60040bfd96bed638bdf4db1ebc85582b4c3625aedb2b1675a6': 'scenario/title.ks',
    '4fb5b23622bc2943232ff9ba98c4b0e7ee39b466058f0ef623a9ca3472fad157': 'scenario/titletadahoro.ks',
    '536c45de2de64a281ae1b116f8248ab5a6f3509f976b1e376c48bf0df69ead06': 'scenario/titletadahoro.ks',
    '5478c89eb062d86009cd6375d629b95e460ecb13d58e44b7c41a5c32b28677e2': 'scenario/title.ks',
    '72186187752536001d783cf4b8237acfb2b44359802401974ecc1254ae8ecc05': 'scenario/title.ks',
    '836c245970736592fa0adc8fee3b8fc6008a8b36181189defbaa6472d775f2fd': 'scenario/title.ks',
    'bb6d07e788dc6eb8eb6a1a70bc5f3a699dbc9517f4ed9147e50ed2d093fbfb96': 'scenario/title.ks',
    'c347677a05424b5fc5c78bd670efbef98d544749ed8248139f10267b02ff9c6f': 'scenario/titletadahoro.ks',
    'df0e1df4ab8c272c9c9e096e0acdd3612811be77aa77fd3bba27b3c34c3f59b8': 'scenario/title.ks',
    'eee7b300886809e5bd6c02304fe3a575912a1f101ef8940e126559f9ae2fe4c3': 'scenario/title.ks',
    'f45fc35a721b812d71115e079a99958f2269d4f3671d6ea563af030dd1a32c16': 'scenario/title.ks',
    'f7e9dc15b159d199da2831a098293662d889ee92e22ea176a8d105e716050e60': 'scenario/titletadahoro.ks',
}


def _hint_value(value):
    return (0 < len(value) <= 256 and value == value.strip()
            and not _INVALID.search(value)
            and not any(c in value for c in '"\x60\\[]%&\r\n\t'))


def _hints(text):
    if len(text) > 65536 or ' hint="' not in text:
        return None
    parts, fields, start = [], [], 0
    for hit in _HINT.finditer(text):
        if len(fields) >= 64 or not _hint_value(hit[1]):
            return None
        parts.extend((text[start:hit.start(1)], '\x00'))
        fields.append(hit.span(1))
        start = hit.end(1)
    if not fields:
        return None
    parts.append(text[start:])
    key = sha256(''.join(parts).encode('utf-8')).hexdigest()
    if key in _HINT_PATHS:
        return _HINT_PATHS[key], fields
    return None


def candidate(file_name, raw):
    """Route scenario pages and verified menu fields. A complete parse is still mandatory."""
    if type(file_name) is str and file_name == morgana_window.PATH:
        try:
            return morgana_window.match(_decode(raw)) is not None
        except FormatError:
            return False
    if type(file_name) is str and file_name == morgana_hint.PATH:
        try:
            return morgana_hint.match(_decode(raw)) is not None
        except FormatError:
            return False
    if type(file_name) is not str or not re.fullmatch(r'scenario/[^/\\]+\.ks', file_name.lower()):
        return False
    try:
        text = _decode(raw)
    except FormatError:
        return False
    if '[p]' in text and '[cm]' in text:
        return True
    menu = _hints(text) or morgana_questions.match(text)
    return menu is not None and file_name.lower() == menu[0]


def _speaker_definition(line):
    """A literal macro must declare both its speaker and its visible name."""
    start = _NAME.match(line)
    if not start or not line.endswith('[endmacro]'):
        return None
    person = display = False
    pos = start.end()
    stop = len(line) - len('[endmacro]')
    while pos < stop:
        index = line.find('[', pos, stop)
        if index < 0:
            break
        tag = _TAG.match(line, index, stop)
        if not tag:
            return None
        name, args = tag.groups()
        if name == 'ctrlSpeakingPerson':
            if person or not _PERSON.fullmatch(args):
                return None
            person = True
        elif name in ('draw_name', 'hisout'):
            value = _LITERAL.fullmatch(args)
            if (not person or display or not value or value[1] != ('name' if name == 'draw_name' else 'txt')
                    or value[2].startswith('&') or not value[2].strip(' -?？\u3000')):
                return None
            display = True
        elif name not in ('delay', 'ctrlHistorySpeakingPersonStart', 'ctrlHistorySpeakingPersonEnd',
                          'hr', 'graph', 'history', 'style', 'locate', 'r'):
            return None
        pos = tag.end()
    if person and display:
        return start[1] or start[2]
    return None


def speaker_ids(raw):
    """Capture only static, uniquely declared speaking macro IDs, never image names."""
    text = _decode(raw)
    seen, valid = set(), set()
    stack = []
    starts = {**_BLOCKS, 'if': 'endif'}
    ends = frozenset(starts.values())
    for number, line in enumerate(text.splitlines(), 1):
        if len(line) > _MAX_LINE or number > 250000:
            raise FormatError('limit', 'Macro line is too large')
        body = line.strip(' \t')
        if not body or body.startswith((';', '*')):
            continue
        if stack and stack[-1] == 'endscript':
            if body in ('[endscript]', '@endscript'):
                stack.pop()
            continue
        if number in _MACRO_OPAQUE and sha256(line.encode()).hexdigest() == _MACRO_OPAQUE[number]:
            continue
        pos = 0
        while pos < len(body):
            if body.startswith('@'):
                tag = _COMMAND.match(body)
                pos = len(body)
            else:
                start = body.find('[', pos)
                if start < 0:
                    break
                if body.startswith('[[', start):
                    pos = start + 2
                    continue
                tag = _TAG.match(body, start)
                if tag:
                    pos = tag.end()
            if not tag:
                raise FormatError('syntax', 'Invalid macro command', str(number))
            op = tag[1].lower()
            if op == 'macro':
                match = _NAME.fullmatch(tag[0])
                if match:
                    name = match[1] or match[2]
                    if name in seen:
                        valid.discard(name)
                    elif not stack and tag.start() == 0 and _speaker_definition(body) == name:
                        valid.add(name)
                    seen.add(name)
                    if len(seen) > 4096 or len(valid) > 256:
                        raise FormatError('limit', 'Too many macro definitions')
            if op in starts:
                if len(stack) >= 64 or (op == 'iscript' and body[pos:].strip()):
                    raise FormatError('syntax', 'Unsupported macro nesting')
                stack.append(starts[op])
            elif op in ends and (not stack or op != stack.pop()):
                raise FormatError('syntax', 'Unexpected macro terminator')
    if stack:
        raise FormatError('syntax', 'Unterminated macro block')
    return sorted(valid)


@dataclass(frozen=True)
class _State:
    speakers: tuple
    spans: tuple
    captions: bool = False
    display: str | None = None


_HISTORY_LAYOUT = frozenset(('[hr]', '[r]', '[p]', '[i]', '[/i]', '[hc]', '[/hc]', '[red]', '[/red]'))


def _literal_history_row(line):
    """Only whole rows of literal history fields and reviewed formatting tags."""
    # One French row has a literal space on either side of the italic
    # phrase. Match this entire row and leave both spaces outside the text.
    if ' [i]' in line:
        return bool(_ITALIC_HISTORY.fullmatch(line))
    i = 0
    for _ in range(48):
        token = _TAG.match(line, i)
        if not token or (token[0] not in _HISTORY_LAYOUT and not _HISTORY.fullmatch(token[0])):
            return False
        i = token.end()
        if i == len(line):
            return True
    return False


def _bookmark_value(value):
    # The window evaluates a leading ampersand. Accept only plain names.
    return (0 < len(value) <= 128 and value == value.strip()
            and any(c.isalpha() for c in value) and _literal_caption(value)
            and not any(c in value for c in '"\x60\\[]%&|@{}$*<>'))


def _display_field(name, tag, line, display):
    if name == 'c':
        return 'caption', _CAPTION.fullmatch(tag)
    if display:
        # All reviewed editions pass title.name directly to setTitle.
        # Their hisout macro reads mp.txt only, conditional on history
        # recording. Never expose the unrelated "text" spelling or IDs.
        other = display in (DISPLAY, BOOKMARKS)
        if name == 'title' and (line.strip(' \t') if other else line) == tag:
            return 'title', _TITLE.fullmatch(tag)
        if name == 'hisout' and (_literal_history_row(line.strip(' \t')) if other else
                                 line in (tag, '[hr]' + tag, tag + '[hr]')):
            return 'history', _HISTORY.fullmatch(tag)
    return None, None


def _parse(raw, speakers, captions=False, display=None):
    text = _decode(raw)
    if prompts := morgana_window.match(text):
        spans = tuple((start, end, False) for _, start, end in prompts)
        units = tuple(Unit(key=key, source=text[start:end], order=i)
                      for i, (key, start, end) in enumerate(prompts))
        return Document(_FORMAT, raw, units, _State(speakers, spans, captions, display))
    if span := morgana_hint.match(text):
        unit = Unit(key=morgana_hint.KEY, source=text[span[0]:span[1]], order=0)
        return Document(_FORMAT, raw, (unit,), _State(speakers, (span,), captions, display))
    if '[p]' not in text and (title := _hints(text)):
        spans = tuple((start, end, False) for start, end in title[1])
        units = tuple(Unit(key=f'button-hint-{i + 1}', source=text[start:end], order=i)
                      for i, (start, end, _) in enumerate(spans))
        return Document(_FORMAT, raw, units, _State(speakers, spans, captions, display))
    if '[p]' not in text and (questions := morgana_questions.match(text)):
        spans = tuple((start, end, False) for _, start, end in questions[1])
        units = tuple(Unit(key=key, source=text[start:end], order=i)
                      for i, (key, start, end) in enumerate(questions[1]))
        return Document(_FORMAT, raw, units, _State(speakers, spans, captions, display))
    ids = frozenset(speakers)
    units, spans, stack = [], [], []
    offset = count = 0
    speaker = None
    page = clear = False
    for number, physical in enumerate(text.splitlines(keepends=True), 1):
        if len(physical) > _MAX_LINE or number > 250000:
            raise FormatError('limit', 'Scenario exceeds line budget')
        base, offset = offset, offset + len(physical)
        line = physical.rstrip('\r\n')
        stripped = line.lstrip(' \t')
        if not stripped:
            continue
        if stack and stack[-1] == 'endscript':
            if stripped.rstrip(' \t') in ('[endscript]', '@endscript'):
                stack.pop()
            continue
        if stripped.startswith(';'):
            # Some localized pages keep the original as a comment between
            # the display macro and its translated line.
            continue
        if stripped.startswith('*'):
            speaker = None
            # The save name follows a single pipe. Never edit the label
            # itself, empty save markers, script blocks, or macro bodies.
            if not stack and display in _BOOKMARK_DIALECTS and (mark := _BOOKMARK.fullmatch(line)):
                value = mark[1].strip()
                if _bookmark_value(value):
                    left = base + mark.start(1) + len(mark[1]) - len(mark[1].lstrip())
                    right = base + mark.start(1) + len(mark[1].rstrip())
                    units.append(Unit(key=f'bookmark-{number}', source=value, order=len(units)))
                    spans.append((left, right, False))
                    if len(units) > _MAX_UNITS:
                        raise FormatError('limit', 'Too many scenario spans')
            continue
        if number in _OPAQUE and sha256(line.encode()).hexdigest() == _OPAQUE[number]:
            speaker = None
            continue
        is_command = stripped.startswith('@')
        pos = ordinal = 0
        while pos < len(line):
            if is_command or (line[pos] == '[' and not line.startswith('[[', pos)):
                tag = _COMMAND.match(stripped) if is_command else _TAG.match(line, pos)
                if not tag:
                    raise FormatError('syntax', 'Unsupported KAG tag', str(number))
                name = tag[1].lower()
                args = None if is_command else tag[2]
                pos = len(line) if is_command else tag.end()
                count += 1
                ordinal += 1
                if count > _MAX_CONTROLS:
                    raise FormatError('limit', 'Scenario exceeds tag budget')
                if name in _BLOCKS:
                    if len(stack) >= 64:
                        raise FormatError('limit', 'Too many nested block tags')
                    if name == 'iscript' and line[pos:].strip():
                        raise FormatError('syntax', 'Unsupported inline script')
                    stack.append(_BLOCKS[name])
                    speaker = None
                elif name in _ENDS:
                    if not stack or name != stack.pop():
                        raise FormatError('syntax', 'Unexpected block terminator')
                elif not stack:
                    page |= name == 'p' and args == ''
                    clear |= name == 'cm' and args == ''
                    # The stock c macro displays mp.text. Never expose the
                    # alignment commands, a dynamic attribute, or a speaker.
                    if captions and not is_command and name in ('c', 'title', 'hisout'):
                        kind, field = _display_field(name, tag[0], line, display)
                        if field and _literal_caption(literal := field[1]):
                            origin = base + tag.start() + field.start(1)
                            left = origin + len(literal) - len(literal.lstrip())
                            right = origin + len(literal.rstrip())
                            key = f'{kind}-{number}-{ordinal}'
                            units.append(Unit(key=key, source=literal.strip(), order=len(units)))
                            spans.append((left, right, False))
                            if len(units) > _MAX_UNITS:
                                raise FormatError('limit', 'Too many scenario spans')
                    if is_command:
                        speaker = None
                    elif name in ids and not args:
                        speaker = name
                    elif (('&' in args or '%' in args or 'cond=' in args.lower())
                          or (name not in _LAYOUT and not (not name.isascii() and args.startswith(' storage=')))):
                        speaker = None
                continue
            start = pos
            while True:
                pos = line.find('[', pos)
                if pos == -1:
                    pos = len(line)
                    break
                if not line.startswith('[[', pos):
                    break
                pos += 2
            if stack:
                continue
            span = line[start:pos]
            left = len(span) - len(span.lstrip(' \t'))
            right = len(span.rstrip(' \t'))
            if right > left:
                key = f'line-{number}-span-{ordinal}'
                source = span[left:right].replace('[[', '[')
                units.append(Unit(key=key, source=source, order=len(units), speaker=speaker))
                spans.append((base + start + left, base + start + right, start == 0))
                if len(units) > _MAX_UNITS:
                    raise FormatError('limit', 'Too many scenario spans')
    if stack or not page or not clear or not units:
        raise FormatError('syntax', 'Expected complete KAG dialogue pages')
    return Document(_FORMAT, raw, tuple(units), _State(speakers, tuple(spans), captions, display))


def parse(raw, config):
    settings = _config(config)
    if settings[2] == morgana_names.DIALECT:
        return morgana_names.parse(raw, settings[0])
    return _parse(raw, *settings)


def render(doc, translations, config):
    if type(doc) is not Document or not isinstance(translations, Mapping):
        raise FormatError('snapshot', 'Expected a KAG document and translations')
    raw = doc.raw
    settings = _config(config)
    if settings[2] == morgana_names.DIALECT:
        return morgana_names.render(doc, translations, settings[0])
    checked = _parse(raw, *settings)

    def verify():
        if (doc.raw != raw or doc.format_id != _FORMAT or doc.units != checked.units
                or doc.state != checked.state or doc.diagnostics != checked.diagnostics
                or type(doc.api_version) is not int or doc.api_version != 1):
            raise FormatError('snapshot', 'Scenario or speaker metadata changed')

    verify()
    known = {unit.key: unit.source for unit in checked.units}
    targets = {}
    budget = 0
    for key in translations:
        if type(key) is not str or len(key) > 64 or key not in known or key in targets:
            raise FormatError('unknown_key', 'Unknown or duplicate scenario span')
        value = translations[key]
        if type(value) is not str or len(value) > _MAX_LINE:
            raise FormatError('text', 'Expected a bounded text span')
        if key.startswith(('caption-', 'title-', 'history-')) and (
                value.strip() != value or not _literal_caption(value)
                or not _CAPTION.fullmatch(f'[c text="{value}"]')):
            raise FormatError('text', 'Expected a nonempty literal KAG display field')
        if key.startswith('bookmark-') and not _bookmark_value(value):
            raise FormatError('text', 'Expected a short literal save name')
        if key.startswith('window-') and not morgana_window.literal(value):
            raise FormatError('text', 'Expected a short literal system prompt fragment')
        if key == morgana_hint.KEY and not morgana_hint.literal(value):
            raise FormatError('text', 'Expected a short literal history tooltip')
        if key.startswith('question-') and not morgana_questions.literal(value):
            raise FormatError('text', 'Expected a short literal prompt fragment')
        if key.startswith('button-hint-') and not _hint_value(value):
            raise FormatError('text', 'Expected a short literal main-menu hint')
        budget += len(value)
        if budget > _MAX_BYTES // 2:
            raise FormatError('limit', 'Combined text exceeds scenario limit')
        if (value != value.strip(' \t') or '\r' in value or '\n' in value or _INVALID.search(value)
                or ('\t' in value and value != known[key])):
            raise FormatError('text', 'A translation cannot change the line structure')
        targets[key] = value
    verify()
    if all(known[k] == v for k, v in targets.items()):
        return raw
    text = _decode(raw)
    parts, desired = [], []
    pos = 0
    for unit, (start, end, first) in zip(checked.units, checked.state.spans, strict=True):
        value = targets.get(unit.key, unit.source)
        if value:
            desired.append((unit.key, value, unit.speaker))
        if value == unit.source:
            continue
        if first and value.lstrip().startswith(('@', '*', ';')):
            raise FormatError('text', 'A translation cannot create a KAG command')
        parts.extend((text[pos:start], value.replace('[', '[[')))
        pos = end
    parts.append(text[pos:])
    try:
        output = b'\xff\xfe' + ''.join(parts).encode('utf-16-le')
    except UnicodeError as exc:
        raise FormatError('encoding', 'Malformed translation text') from exc
    reread = _parse(output, checked.state.speakers, checked.state.captions, checked.state.display)
    if [(unit.key, unit.source, unit.speaker) for unit in reread.units] != desired:
        raise FormatError('structure', 'Translation changed scenario control structure')
    return output
