"""Own lexical editor for plain MGScript OutputLine literals, not a compiler.

Signature facts: https://wiki.07th-mod.com/developer/scripting/on-scripting/
No decompiled game/engine code, compiler, game script or fixture is bundled.
"""
from collections.abc import Mapping
from dataclasses import dataclass
import json
import re

from scriptneko.sdk import Diagnostic, Document, FormatError, Unit

MAX_BYTES = 64 * 1024**2
MAX_TEXT = 1000000
MAX_TOKENS = 250000
IDENTIFIER = re.compile(r'[A-Za-z_][A-Za-z0-9_]*')


@dataclass(frozen=True)
class Token:
    kind: str
    text: str
    start: int
    end: int


def tokens(text):
    result, pos = [], 0
    while pos < len(text):
        if text[pos].isspace():
            pos += 1
            continue
        if text.startswith('//', pos):
            endings = [ending for ending in (text.find('\n', pos), text.find('\r', pos)) if ending >= 0]
            pos = min(endings) if endings else len(text)
            continue
        if text.startswith('/*', pos):
            end = text.find('*/', pos + 2)
            if end < 0:
                raise FormatError('syntax', 'Unterminated script comment')
            pos = end + 2
            continue
        start = pos
        if text[pos] in '\"\'':
            quote = text[pos]
            pos += 1
            while pos < len(text):
                if text[pos] == '\\':
                    pos += 2
                elif text[pos] == quote:
                    pos += 1
                    break
                elif text[pos] in '\r\n':
                    raise FormatError('syntax', 'Literal source newlines need an explicit script variant')
                else:
                    pos += 1
            else:
                raise FormatError('syntax', 'Unterminated script literal')
            result.append(Token('string' if quote == '"' else 'character', text[start:pos], start, pos))
            if len(result) > MAX_TOKENS:
                raise FormatError('limit', 'Script exceeds its token budget')
            continue
        name = IDENTIFIER.match(text, pos)
        if name:
            pos += len(name[0])
            result.append(Token('name', name[0], start, pos))
        else:
            pos += 1
            result.append(Token('symbol', text[start:pos], start, pos))
        if len(result) > MAX_TOKENS:
            raise FormatError('limit', 'Script exceeds its token budget')
    return result


def arguments(rows, opening):
    groups, current, stack = [], [], ['(']
    for position in range(opening + 1, len(rows)):
        token = rows[position]
        if token.kind == 'symbol':
            if token.text in '([{':
                stack.append(token.text)
            elif token.text in ')]}':
                if not stack or stack.pop() != {')': '(', ']': '[', '}': '{'}[token.text]:
                    raise FormatError('syntax', 'Mismatched call delimiter')
                if not stack:
                    groups.append(current)
                    return groups, position
            elif token.text == ',' and len(stack) == 1:
                groups.append(current)
                current = []
                continue
        current.append(token)
    raise FormatError('syntax', 'Unterminated dialogue function call')


def literal(group):
    if len(group) != 1 or group[0].kind != 'string':
        return None
    raw = group[0].text
    try:
        value = json.loads(raw)
    except (ValueError, UnicodeError) as error:
        raise FormatError('syntax', 'Unsupported string escape in a dialogue literal') from error
    if type(value) is not str or any(ord(char) < 32 and char not in '\n\r\t' for char in value):
        raise FormatError('text', 'Unsupported control character in dialogue')
    if len(value) > MAX_TEXT:
        raise FormatError('limit', 'Dialogue literal exceeds 1000000 characters')
    try:
        value.encode('utf-8', errors='strict')
    except UnicodeError as error:
        raise FormatError('text', 'Source dialogue requires valid Unicode') from error
    return value


class MGScriptSource:
    api_version = 1
    version = '1.0.0'
    format_id = 'vn_mgscript:source'

    def validate_config(self, config):
        if (not isinstance(config, Mapping) or set(config) != {'variant', 'language'}
                or config['variant'] != 'outputline-source-v1' or config['language'] not in {'en', 'ja'}):
            raise FormatError('config', 'Choose outputline-source-v1 with an explicit en or ja source')

    def parse(self, raw, config):
        self.validate_config(config)
        if type(raw) is not bytes or len(raw) > MAX_BYTES:
            raise FormatError('limit', 'MGScript source exceeds 64 MiB')
        bom = b'\xef\xbb\xbf' if raw.startswith(b'\xef\xbb\xbf') else b''
        try:
            text = raw[len(bom):].decode('utf-8', errors='strict')
        except UnicodeError as error:
            raise FormatError('encoding', 'Expected plain UTF-8 source, not compiled MG bytecode') from error
        if any(ord(char) < 32 and char not in '\n\r\t' for char in text):
            raise FormatError('encoding', 'Binary or transformed sources are not supported')
        rows = tokens(text)
        units, spans, skipped = [], [], 0
        counter, pos = 0, 0
        while pos + 1 < len(rows):
            token = rows[pos]
            if token.kind != 'name' or token.text not in {'OutputLine', 'OutputLineAll'} or rows[pos + 1].text != '(':
                pos += 1
                continue
            groups, end = arguments(rows, pos + 1)
            counter += 1
            expected = 5 if token.text == 'OutputLine' else 3
            if len(groups) != expected:
                raise FormatError('variant', 'Dialogue call signature differs from the selected source variant')
            index = (3 if config['language'] == 'en' else 1) if expected == 5 else (1 if config['language'] == 'en' else 0)
            value = literal(groups[index])
            if value is None:
                if not (len(groups[index]) == 1 and groups[index][0].text == 'NULL'):
                    skipped += 1
            elif value:
                key = f'call-{counter}'
                speaker = literal(groups[index - 1]) if expected == 5 else None
                units.append(Unit(key=key, source=value, speaker=speaker, order=len(units)))
                source = groups[index][0]
                spans.append((key, source.start, source.end))
                if len(units) > 100000:
                    raise FormatError('limit', 'Source exceeds 100000 dialogue calls')
            pos = end + 1
        diagnostics = ((Diagnostic('dynamic_text', 'Dynamic dialogue expressions are retained unchanged', severity='warning'),) if skipped else ())
        state = (tuple(sorted(config.items())), bom, text, tuple(spans))
        return Document(self.format_id, raw, tuple(units), state, diagnostics)

    def render(self, document, translations, config):
        checked = self.parse(document.raw, config)
        if (document.format_id != self.format_id or document.state != checked.state or document.units != checked.units
                or not isinstance(translations, Mapping)):
            raise FormatError('snapshot', 'Source snapshot or language variant changed')
        known = {unit.key: unit.source for unit in checked.units}
        if set(translations) - set(known):
            raise FormatError('unknown_key', 'Unknown MGScript literal identity')
        patches, projected = [], len(checked.state[2])
        for key, start, end in checked.state[3]:
            if key not in translations or translations[key] == known[key]:
                continue
            value = translations[key]
            if (type(value) is not str or len(value) > MAX_TEXT
                    or any(ord(char) < 32 and char not in '\n\r\t' for char in value)):
                raise FormatError('text', 'Invalid dialogue literal')
            try:
                value.encode('utf-8')
            except UnicodeError as error:
                raise FormatError('text', 'Literal requires valid Unicode') from error
            encoded = json.dumps(value, ensure_ascii=False)
            projected += len(encoded) - (end - start)
            if projected > MAX_BYTES:
                raise FormatError('limit', 'Rendered source exceeds its character budget')
            patches.append((start, end, encoded))
        if not patches:
            return document.raw
        parts, previous = [], 0
        for start, end, value in patches:
            parts.extend((checked.state[2][previous:start], value))
            previous = end
        parts.append(checked.state[2][previous:])
        output = checked.state[1] + ''.join(parts).encode('utf-8')
        if len(output) > MAX_BYTES:
            raise FormatError('limit', 'Rendered source exceeds 64 MiB')
        reparsed = self.parse(output, config)
        expected = [(unit.key, translations.get(unit.key, unit.source), unit.speaker) for unit in checked.units]
        if [(unit.key, unit.source, unit.speaker) for unit in reparsed.units] != [value for value in expected if value[1]]:
            raise FormatError('structure', 'Literal edit changed source control structure')
        return output
