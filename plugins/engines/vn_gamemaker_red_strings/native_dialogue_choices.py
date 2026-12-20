# SPDX-License-Identifier: GPL-3.0-only
"""Native loader-view prose and QUESTION text, retaining physical control bytes.

The native file reader removes line comments and CR/LF before interpreting
commands. QUESTION arguments alternate visible text and opaque routing data;
only the even text arguments are projected. No instruction is evaluated.
"""
from dataclasses import dataclass
import re
import unicodedata
from scriptneko.sdk import Document, Unit, FormatError
from .native_safety import configuration, mapping, same
from .preformat_literals import TOKEN, plain, RESERVED

MAX_BYTES = 512 * 1024
MAX_UNITS = 50000


def fail(code, message):
    raise FormatError(code, message)


def loader_view(text, allow_bom):
    position = 1 if allow_bom and text.startswith('\ufeff') else 0
    native, offsets = [], []
    while position < len(text):
        if text.startswith('//', position):
            while position < len(text) and text[position] not in '\r\n':
                position += 1
        elif text[position] in '\r\n':
            position += 1
        else:
            native.append(text[position]); offsets.append(position); position += 1
    return ''.join(native), tuple(offsets)


def physical_spans(offsets):
    spans = []
    for position in offsets:
        if spans and spans[-1][1] == position:
            spans[-1] = (spans[-1][0], position + 1)
        else:
            spans.append((position, position + 1))
    return tuple(spans)


@dataclass(frozen=True)
class State:
    text: str
    groups: tuple


class NativeDialogue:
    api_version, version = 1, '1.0.0'
    allow_bom, include_choices = False, True

    @classmethod
    def validate_config(cls, config):
        try:
            value = configuration(config)
        except ValueError as error:
            raise FormatError('config', 'Unstable native dialogue configuration') from error
        if value != {'variant': cls.variant}:
            fail('config', 'Select the exact loader-view dialogue variant')

    def parse(self, raw, config):
        self.validate_config(config)
        if (type(raw) is not bytes or not 1 <= len(raw) <= MAX_BYTES
                or not self.allow_bom and raw.startswith(b'\xef\xbb\xbf')):
            fail('limit', 'Expected bounded native UTF-8 dialogue bytes')
        try:
            text = raw.decode('utf8', 'strict')
        except UnicodeError as error:
            raise FormatError('encoding', 'Native dialogue must be strict UTF-8') from error
        if '\0' in text:
            fail('variant', 'Native dialogue contains a NUL')
        native, offsets = loader_view(text, self.allow_bom)
        units, groups, position, actor = [], [], 0, None

        def emit(start, end, key, speaker):
            value = native[start:end]; leading = len(value) - len(value.lstrip()); trailing = len(value.rstrip())
            if leading >= trailing:
                return
            value = value[leading:trailing]
            if not plain(value):
                fail('variant', 'Unknown native scalar/control in a prose field')
            if len(units) >= MAX_UNITS:
                fail('limit', 'Native dialogue literal count exceeds its bound')
            spans = physical_spans(offsets[start+leading:start+trailing])
            units.append(Unit(key, value, speaker=speaker, order=len(units))); groups.append(spans)

        tokens = tuple(TOKEN.finditer(native))
        for ordinal, token in enumerate((*tokens, None)):
            end = len(native) if token is None else token.start()
            emit(position, end, f'literal-{ordinal:05d}', actor)
            if token is None:
                break
            value = token.group()
            if value in ('[', ']') or value.startswith('[') and '[' in value[1:]:
                fail('variant', 'An incomplete or nested native command is not a prose field')
            if value.startswith('[QUESTION:'):
                body_start, body_end = token.start()+10, token.end()-1
                body = native[body_start:body_end]
                fields = []
                at = 0
                for separator in re.finditer(r'\|', body):
                    fields.append((body_start+at, body_start+separator.start())); at = separator.end()
                fields.append((body_start+at, body_end))
                if not 2 <= len(fields) <= 64 or len(fields) % 2:
                    fail('variant', 'QUESTION requires reviewed text/routing argument pairs')
                if self.include_choices:
                    for option in range(0, len(fields), 2):
                        start, end = fields[option]
                        # Routing fields (including conditional suffix syntax)
                        # are never decoded as natural language or rewritten.
                        label = native[slice(*fields[option+1])]
                        if not label or len(label) > 8192:
                            fail('variant', 'QUESTION routing field is empty or exceeds its bound')
                        cursor = start
                        for part, inner in enumerate((*TOKEN.finditer(native, start, end), None)):
                            stop = end if inner is None else inner.start()
                            emit(cursor, stop, f'choice-{ordinal:05d}-{option//2:02d}-{part:03d}', None)
                            if inner is None:
                                break
                            if inner.group() in ('[', ']'):
                                fail('variant', 'Unqualified command syntax inside QUESTION text')
                            cursor = inner.end()
            elif value.startswith('[NAME:'):
                name = value[6:-1]
                actor = name if (0 < len(name) <= 256 and not any(c in RESERVED or unicodedata.category(c).startswith('C') for c in name)) else None
            elif value in ('[CLEAR]', '[CONTINUE]', '[END]'):
                actor = None
            position = token.end()
        return Document(self.format_id, raw, tuple(units), State(text, tuple(groups)))

    @staticmethod
    def template(document):
        spans = sorted((start,end,unit.key,unit.speaker,part==0)
                       for unit, group in zip(document.units, document.state.groups, strict=True)
                       for part,(start,end) in enumerate(group))
        parts = []; position = 0
        def raw(value):
            if parts and type(parts[-1]) is str:
                parts[-1] += value
            elif value:
                parts.append(value)
        for start,end,key,speaker,first in spans:
            if start < position:
                fail('snapshot', 'Overlapping native prose spans')
            raw(document.state.text[position:start])
            if first:
                parts.append((key,speaker))
            position = end
        raw(document.state.text[position:])
        return tuple(parts)

    def render(self, document, replacements, config):
        if type(document) is not Document:
            fail('snapshot', 'Expected a native loader-view dialogue snapshot')
        before = self.parse(document.raw, config)
        if not same(document, before):
            fail('snapshot', 'Native loader-view dialogue snapshot changed')
        try:
            changes = mapping(replacements, MAX_UNITS)
        except ValueError as error:
            raise FormatError('mapping', 'Unstable native dialogue targets') from error
        known = {u.key for u in before.units}
        if not same(document, before) or set(changes)-known:
            fail('literal', 'Only known native prose/choice text without new commands may be edited')
        patches = []; projected = len(before.raw)
        for unit, group in zip(before.units, before.state.groups, strict=True):
            target = changes.get(unit.key, unit.source)
            if not plain(target) or target != target.strip():
                fail('literal', 'Only native prose without new commands may be edited')
            if target == unit.source:
                continue
            projected += len(target.encode('utf8'))-len(unit.source.encode('utf8'))
            if projected > MAX_BYTES:
                fail('limit', 'Native dialogue targets exceed512KiB')
            for part,(start,end) in enumerate(group):
                patches.append((start,end,target if part==0 else ''))
        parts = []; position = 0
        for start,end,target in sorted(patches):
            parts.extend((before.state.text[position:start],target)); position=end
        result = ''.join((*parts,before.state.text[position:])).encode('utf8'); after=self.parse(result,config)
        if (self.template(before)!=self.template(after)
                or tuple((u.key,u.source,u.speaker) for u in after.units)
                !=tuple((u.key,changes.get(u.key,u.source),u.speaker) for u in before.units)
                or not same(document,before)):
            fail('metadata', 'Native edit changed command/routing bytes, physical comments or speaker identities')
        return result


class CachedDialogueChoices(NativeDialogue):
    format_id = 'vn_gamemaker_red_strings:cached-dialogue-and-choices'
    variant = 'red-strings-native-cached-dialogue-and-choices-v1'


class RawDialogueChoices(NativeDialogue):
    allow_bom = True
    format_id = 'vn_gamemaker_red_strings:raw-dialogue-and-choices'
    variant = 'red-strings-native-bom-raw-dialogue-and-choices-v1'
