# SPDX-License-Identifier: GPL-3.0-only
"""Edit plain lines in complete, explicitly delimited Raging Loop messages."""

from dataclasses import dataclass
import re
from struct import pack, unpack_from
import unicodedata

from scriptneko.sdk import Document, FormatError, Unit
from .freeze import mapping as capture_mapping


VARIANT = 'raging-loop-unity-2018-windows-textasset-message-lines-v1'
FORMAT_ID = 'vn_unity_container:raging-loop-messages'
CONFIG = {'variant': VARIANT}
MAX_BYTES = 4 * 1024**2
MAX_LINES = 150_000
MAX_TARGET = 8192
PADDING = ' \t\u3000'
RESERVED = frozenset('#%$[]{}<>\\')
NAME = re.compile(r'#MesName\(([^()\r\n]*)\)')
START = re.compile(r'#MesSta\((?:[A-Za-z0-9_]{1,32},[0-9]{1,2})?\)')
VOICE_BEFORE_START = re.compile(r'#SoundEffect\([A-Za-z0-9_]{1,16},-?[0-9]{1,2}\)')
RUBY_NAME = re.compile(r'%rbs([^%{}]{1,96})\{([^%{}]{1,96})\}%rbe')


def fail(code, detail):
    raise FormatError(code, detail)


def decode(raw):
    if type(raw) is not bytes or not 8 <= len(raw) <= MAX_BYTES:
        fail('textasset', 'Raging Loop TextAsset size is outside the verified range')
    length, = unpack_from('<I', raw)
    aligned = (4 + length + 3) & ~3
    if not 1 <= length <= 128 or aligned + 4 > len(raw) or any(raw[4 + length:aligned]):
        fail('textasset', 'Raging Loop TextAsset name framing differs')
    size, = unpack_from('<I', raw, aligned)
    end = aligned + 4 + size
    if not size or ((end + 3) & ~3) != len(raw) or any(raw[end:]):
        fail('textasset', 'Raging Loop TextAsset payload framing differs')
    try:
        name = raw[4:4 + length].decode('utf8')
        bom = b'\xef\xbb\xbf' if raw[aligned + 4:aligned + 7] == b'\xef\xbb\xbf' else b''
        text = raw[aligned + 4 + len(bom):end].decode('utf8')
    except UnicodeDecodeError as error:
        raise FormatError('textasset', 'Raging Loop TextAsset text must use native UTF-8') from error
    return name, raw[:aligned], bom, text


def encode(prefix, bom, text):
    payload = bom + text.encode('utf8')
    raw = prefix + pack('<I', len(payload)) + payload
    if len(raw) > MAX_BYTES:
        fail('limit', 'Raging Loop TextAsset edit exceeds the native object budget')
    return raw + bytes(-len(raw) % 4)


def literal(value):
    return (value and not (set(value) & RESERVED)
            and all(unicodedata.category(char) not in ('Cc','Cf','Cs','Zl','Zp') for char in value))


def speaker_label(source):
    if not source or len(source) > 256 or source != source.strip(PADDING):
        return None
    # The pinned renderer sends a MesName value into Message.Mes. rb/s begins
    # a ruby annotation, braces store its reading, and rb/e closes it. Only a
    # complete literal annotation contributes its base text to the UI label.
    if any(not literal(m[1]) or not literal(m[2]) for m in RUBY_NAME.finditer(source)):
        return None
    value = RUBY_NAME.sub(lambda m:m[1], source)
    return value if len(value) <= 128 and literal(value) else None


@dataclass(frozen=True, slots=True)
class Span:
    line: int
    start: int
    stop: int


@dataclass(frozen=True, slots=True)
class Snapshot:
    spans: tuple
    recognized_frames: int
    unqualified_frames: int
    excluded_inner_lines: int
    opaque_speaker_frames: int


def plain_line(value):
    if len(value) <= MAX_TARGET and literal(value):
        return ((0,len(value),''),)
    return ()


def messages(text, projection=plain_line):
    spans, units = [], []
    name = None
    voice = False
    frame = None
    suspect = False
    recognized = unqualified = excluded = opaque_names = 0
    position = 0
    for number, line in enumerate(text.split('\n'), 1):
        if number > MAX_LINES:
            fail('limit', 'Raging Loop script exceeds the native physical line budget')
        offset, position = position, position + len(line) + 1
        content = line.removesuffix('\r')
        if '\r' in content:
            fail('textasset', 'Raging Loop script uses an unverified line boundary')
        if START.fullmatch(content):
            if frame is not None:
                unqualified += 1
                frame = None
            if name is not None:
                frame = (name, [])
                suspect = False
        elif content == '#MesEnd()':
            if frame is None or suspect:
                unqualified += 1
            else:
                recognized += 1
                raw_speaker, body = frame
                speaker = speaker_label(raw_speaker)
                if raw_speaker and speaker is None:
                    opaque_names += 1
                for span, value in body:
                    segments = projection(value)
                    if not segments:
                        excluded += 1
                        continue
                    for start, stop, suffix in segments:
                        spans.append(Span(span.line,span.start+start,span.start+stop))
                        key = f'message-line-{span.line:06d}' + suffix
                        units.append(Unit(key,value[start:stop],speaker=speaker or None,order=len(units)))
            frame = None
        elif frame is not None:
            value = content.strip(PADDING)
            if value.startswith('#'):
                suspect = True
            elif value:
                start = offset + len(content) - len(content.lstrip(PADDING))
                frame[1].append((Span(number, start, start + len(value)), value))
        matched = NAME.fullmatch(content)
        if matched:
            name, voice = matched[1], False
        elif name is not None and not voice and VOICE_BEFORE_START.fullmatch(content):
            voice = True
        else:
            name, voice = None, False
    if frame is not None:
        unqualified += 1
    return tuple(units), Snapshot(tuple(spans), recognized, unqualified, excluded, opaque_names)


class RagingLoopMessages:
    api_version = 1
    format_id = FORMAT_ID
    version = '1.0.0'
    native_configuration = CONFIG
    project_line = staticmethod(plain_line)

    @classmethod
    def validate_config(cls, config):
        try:
            accepted = capture_mapping(config, 1)
        except ValueError as error:
            raise FormatError('config', 'Raging Loop message configuration could not be captured') from error
        if accepted != cls.native_configuration:
            fail('config', 'Select the exact Raging Loop TextAsset message variant')

    def parse(self, raw, config):
        self.validate_config(config)
        _, _, _, text = decode(raw)
        units, snapshot = messages(text,self.project_line)
        return Document(self.format_id,raw,units,snapshot)

    def render(self, document, translations, config):
        if type(document) is not Document or type(document.raw) is not bytes:
            fail('snapshot', 'Raging Loop writer needs its original parsed document')
        baseline = self.parse(document.raw, config)
        if document != baseline:
            fail('snapshot', 'Raging Loop document does not match a fresh native read')
        try:
            targets = capture_mapping(translations, MAX_LINES)
        except ValueError as error:
            raise FormatError('mapping', 'Raging Loop message targets could not be captured') from error
        if document != baseline:
            fail('snapshot', 'Raging Loop document changed during target capture')
        keys = {unit.key for unit in baseline.units}
        if targets.keys() - keys:
            fail('unknown_key', 'Unknown Raging Loop literal message line')
        for value in targets.values():
            if type(value) is not str or not 1 <= len(value) <= MAX_TARGET or value != value.strip(PADDING) or not literal(value):
                fail('literal', 'Targets must preserve physical line boundaries and cannot add native controls')
        if all(targets.get(unit.key, unit.source) == unit.source for unit in baseline.units):
            return baseline.raw
        _, prefix, bom, text = decode(baseline.raw)
        chunks, offset, estimated_bytes = [], 0, 0
        for span, unit in zip(baseline.state.spans, baseline.units, strict=True):
            if unit.key not in targets:
                continue
            value = targets[unit.key]
            estimated_bytes += len(value.encode('utf8')) - len(unit.source.encode('utf8'))
            chunks.extend((text[offset:span.start], value))
            offset = span.stop
        if len(baseline.raw) + estimated_bytes > MAX_BYTES:
            fail('limit', 'Raging Loop translation exceeds the native object budget')
        chunks.append(text[offset:])
        result = encode(prefix, bom, ''.join(chunks))
        parsed = self.parse(result, config)
        expected = [(u.key, targets.get(u.key, u.source), u.speaker) for u in baseline.units]
        if [(u.key,u.source,u.speaker) for u in parsed.units] != expected:
            fail('literal', 'Raging Loop substitution altered the native dialogue projection')
        return result
