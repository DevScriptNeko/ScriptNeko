# SPDX-License-Identifier: GPL-3.0-only
"""Plain English ONS scripts, physical lines and quoted choice payloads only."""
from collections.abc import Mapping
from dataclasses import dataclass
import re
from scriptneko.sdk import Document, Unit, FormatError

MAX = 4 * 1024**2
CONTROL = re.compile(r'\\|@|![swd](?:d|\d+)|#(?:[0-9a-fA-F]{6})?|[$%]\d*|[~^_{}[\]]|/|\x60')
VARIABLE = re.compile(rb'mov +\$(\d+), *"([^"]+)"')
OPTION = re.compile(rb'"(\x60?)([^"]+)"\s*,\s*\*[a-zA-Z0-9_]+')
SCRIPTS = ('plain-song', 'christmas-special', 'bottom-of-heart', 'flood-of-tears',
           'poor-little-bird', 'visions-other-side')
# Keys refer to physical lines of the exact English release selected by the
# source hashes. Attributions rely on dialogue tags, not on visible sprites.
# A changed text must keep the original physical line layout.
ATTRIBUTION = {
    'poor-little-bird': {
        146: 'Woman', 147: 'Woman',                  # 142, continues to 147
        197: 'People in the house', 210: 'People in the house',  # 193, 206
        222: 'Little bird', 241: 'Little bird',     # 218, 233-237
        283: 'Sun', 295: 'God', 309: 'Little bird',  # 287, 291, 305/313
        360: 'A bird', 370: 'Another bird', 380: 'Another bird',  # 356/365/375
        394: 'Little bird', 417: 'Little bird', 458: 'Little bird',  # 390/421/463
        554: 'God', 567: 'God', 575: 'God', 617: 'Little bird', # 550/571/608-621
        **{i: 'Eno' for i in range(649, 690, 5)},    # printed name cards
        **{i: 'Ed' for i in (692, 694, 696, 698, 700, 702, 708, 710, 712)},
    },
    'visions-other-side': {
        610: 'Chisato Mikogami',  # 605-613, explicit self-introduction
        731: 'Fishman',           # 734
        805: 'Chiyu',             # 808
        1009: 'Narrator',         # 1012, first-person attribution
        1044: 'Fishman',          # 1041
    },
}



@dataclass(frozen=True)
class Span:
    index: int
    start: int
    end: int
    option: bool


class FestivalScript:
    api_version = 1
    format_id = 'vn_ons_english:plain-story'
    version = '1.0.0'

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or set(config) != {'edition'} or config['edition'] not in SCRIPTS:
            raise FormatError('config', 'Select a supported standalone English edition')

    def parse(self, raw, config):
        self.validate_config(config)
        if type(raw) is not bytes or not 0 < len(raw) <= MAX or b'\x00' in raw:
            raise FormatError('format', 'Expected a bounded uncompressed English script')
        game = config['edition']
        units, spans, names = [], [], {}
        pending = None
        flood = game == 'flood-of-tears'
        # Dated PFSL notes are comments preceding the original *define line.
        offset = 0
        if game in ('flood-of-tears', 'visions-other-side') and raw.startswith(b'; ScriptNeko PFSL '):
            marker = b'; End ScriptNeko PFSL\r\n'
            head, sep, body = raw.partition(marker)
            if not sep or not body.startswith(b'*define') or not all(
                    line.startswith(b'; ') for line in head.splitlines()):
                raise FormatError('structure', 'Invalid modification log')
            offset = len(head)+len(sep)
        option_tail = False

        def emit(start, end, speaker=None, option=False):
            part = raw[start:end]
            try:
                value = part.decode('cp932')
            except UnicodeError as exc:
                raise FormatError('encoding', 'Malformed text in the selected script') from exc
            if not value.strip():
                return
            if len(units) >= 50000 or len(part) > 8192:
                raise FormatError('limit', 'Script text exceeds the supported size')
            units.append(Unit(f'line-{number}-{slot}', value, order=len(units), speaker=speaker))
            spans.append(Span(len(units)-1, start, end, option))

        for number, line in enumerate(raw[offset:].splitlines(keepends=True), 1):
            start = offset + len(line) - len(line.lstrip(b' \t'))
            offset += len(line)
            value = line.strip(b' \t\r\n')
            if not value or value.startswith(b';'):
                continue
            speaker, pending = pending, None
            slot = 0
            if game in ('plain-song', 'christmas-special'):
                assign = VARIABLE.fullmatch(value)
                if assign and assign[1] in (b'1', b'2', b'3', b'4', b'5', b'6'):
                    if assign[1] in names or not re.fullmatch(rb'[A-Za-z ]{1,40}', assign[2]):
                        raise FormatError('structure', 'Unexpected speaker variable assignment')
                    names[assign[1]] = assign[2].decode('ascii').strip()
                    continue
                if value.startswith(b'$') and value[1:] in names:
                    pending = names[value[1:]]
                    continue
            if game == 'poor-little-bird' and number in (*range(646,687,5),691,695,707):
                if value not in (b'\x60Eno', b'\x60Ed'):
                    raise FormatError('structure', 'Expected the original name card')
                continue
            if flood or game in ATTRIBUTION:
                if option_tail or re.match(rb'^(?:if %13=2 )?select(?:\s|$|")',value):
                    rest = value if option_tail else value.split(b'select',1)[1].lstrip()
                    pos = start + len(value)-len(rest)
                    option_tail = not rest or rest.endswith(b',')
                    while rest:
                        m = OPTION.match(rest)
                        if not m or not m[1] or rest[m.end():m.end()+1] not in (b'',b','):
                            raise FormatError('structure', 'Malformed scenario option')
                        slot += 1
                        emit(pos+m.start(2), pos+m.end(2), option=True)
                        rest = rest[m.end()+1:]
                        pos += m.end()+1
                    continue
                if speaker and not value.startswith(b'\x60"'):
                    raise FormatError('structure', 'Expected a quoted line after a speaker')
                if flood and not speaker and raw.startswith(b'`"', offset) and re.fullmatch(rb'\x60[A-Za-z?][A-Za-z0-9 ,?]{0,30}(?:\x81\x40)?', value):
                    pending = value[1:].decode('cp932').strip()
                    continue
            if re.match(rb'^select\s*"', value):
                matches = list(OPTION.finditer(value))
                if not matches or len(matches)*2 != value.count(b'"'):
                    raise FormatError('structure', 'Unsupported choice command')
                for slot, m in enumerate(matches, 1):
                    emit(start+m.start(2), start+m.end(2), option=True)
                continue
            if value.startswith(b'\x60'):
                begin = start+1+int(flood and bool(speaker))
            elif game == 'christmas-special' and number in (271,315,1018,1056) and value.startswith((b'"',b'.')):
                begin = start + 1
            else:
                continue
            if game == 'bottom-of-heart' and number in (
                    231,286,303,365,421,440,506,545,573,581,587,613,680,731):
                label = re.match(rb'^\x60 *([A-Za-z]+): ', value)
                if label:
                    speaker = label[1].decode('ascii')
                    begin = start+label.end()
            end = start+len(value)
            try:
                line_text = raw[begin:end].decode('cp932')
            except UnicodeError as exc:
                raise FormatError('encoding', 'Malformed scenario line') from exc
            end -= len(line_text) - len(line_text.rstrip('\\@/'))
            emit(begin, end, ATTRIBUTION.get(game, {}).get(number, speaker))
        if (flood or game in ATTRIBUTION) and (pending or option_tail):
            raise FormatError('structure', 'Unfinished label or choice')
        if not units:
            raise FormatError('format', 'No supported script lines found')
        return Document(self.format_id, raw, tuple(units), (game,tuple(spans)))

    def render(self, document, translations, config):
        doc = self.parse(document.raw, config)
        if (doc.format_id != document.format_id or doc.units != document.units
                or doc.state != document.state or not isinstance(translations, Mapping)):
            raise FormatError('snapshot', 'Script snapshot mismatch')
        if set(translations) - {u.key for u in doc.units}:
            raise FormatError('unknown_key', 'No such passage')
        output = bytearray()
        previous = 0
        for span in doc.state[1]:
            unit = doc.units[span.index]
            value = translations.get(unit.key, unit.source)
            if value == unit.source:
                continue
            if (type(value) is not str or len(value) > 8192 or not value.strip()
                    or any(ord(c)<32 or ord(c)==127 for c in value)
                    or CONTROL.findall(value) != CONTROL.findall(unit.source)
                    or (span.option and '"' in value)
                    or re.search(r'![swd](?!d|[0-9])', value)):
                raise FormatError('syntax', 'Keep all commands and choice delimiters intact')
            try:
                payload = value.encode('cp932')
            except UnicodeError as exc:
                raise FormatError('encoding', 'Use characters supported by Windows-932') from exc
            output.extend(doc.raw[previous:span.start])
            output.extend(payload)
            previous = span.end
            if len(output) > MAX:
                raise FormatError('limit', 'Translated script too large')
        if not previous:
            return doc.raw
        output.extend(doc.raw[previous:])
        result = bytes(output)
        if config['edition'] in ('flood-of-tears','visions-other-side'):
            from datetime import datetime, timezone
            if not result.startswith(b'*define'):
                raise FormatError('structure', 'Edit the original script instead of a previously exported copy')
            stamp = datetime.now(timezone.utc).date().isoformat()
            notes = [f'; ScriptNeko PFSL modifications {stamp} UTC',
                     '; Story and choice text replacements. Original physical line and slot. Windows-932 bytes in hex.']
            for unit in doc.units:
                new = translations.get(unit.key,unit.source)
                if new == unit.source:
                    continue
                notes.append('; '+unit.key)
                for field, text in [('before',unit.source),('after',new)]:
                    payload = text.encode('cp932').hex()
                    notes.extend('; '+field+' '+payload[j:j+100] for j in range(0,len(payload),100))
            notes.append('; End ScriptNeko PFSL')
            result = ('\r\n'.join(notes)+'\r\n').encode('ascii') + result
        check = self.parse(result, config)
        if [(u.key,u.source,u.speaker) for u in check.units] != [
                (u.key,translations.get(u.key,u.source),u.speaker) for u in doc.units]:
            raise FormatError('structure', 'Rebuilt script changed the passage layout')
        return result


def setup(context):
    context.register_format(FestivalScript())
