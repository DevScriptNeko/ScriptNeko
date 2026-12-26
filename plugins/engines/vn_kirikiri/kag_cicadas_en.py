# SPDX-License-Identifier: GPL-3.0-only
"""English wrap runs, paired ruby and literal endings in one reviewed KS.

The layout digest covers every command outside the editable spans, including
the original speaker calls. No role is inferred from dialogue or image names.
"""
from dataclasses import dataclass, replace

from scriptneko.sdk import Document, FormatError, Unit

from . import kag_attributes as attrs
from . import kag_wrap as wrap

# Keyed boundaries for 307 wrap runs, four ruby pairs and three ending names.
_LAYOUT = '1669936fbc1b343bdbb34bd85681be845bf22056bc3aac6d6d209c1ab852ebcd'


@dataclass(frozen=True)
class _State:
    fields: tuple
    spans: tuple
    body: Document


def parse(raw, config):
    body = wrap.parse(raw, config)
    text, _ = wrap._decode(raw, body.state.encoding)
    rows = list(zip(body.units, body.state.spans, strict=True))
    gaps = [(left, right, u.key) for u, (left, right) in rows]
    fields, speakers, spans, units = [], {}, [], []
    offset = 0
    for number, physical in enumerate(text.splitlines(keepends=True), 1):
        line = physical.rstrip('\r\n')
        if line.startswith(('[ps ', '[ps]')) and line.endswith('[pe]'):
            match = wrap._PS.match(line)
            if match and line.count('[ps') == line.count('[pe]') == 1:
                speakers[number] = match[1]
            for i, ruby in enumerate(attrs._PAIR.finditer(line)):
                if number not in speakers or len(fields) >= attrs._MAX_FIELDS:
                    raise FormatError('structure', 'Unexpected English ruby or speaker')
                key = f'exruby-{number}-{i}'
                main, reading = key + '-text', key + '-ruby'
                fields.append(attrs.Field('exruby', number, i, main, reading, speakers[number]))
                for group, name in ((2, main), (1, reading)):
                    units.append(Unit(name, ruby[group], speaker=speakers[number]))
                    spans.append((offset + ruby.start(group), offset + ruby.end(group), name))
        elif title := attrs._TITLE.fullmatch(line):
            if len(fields) >= attrs._MAX_FIELDS:
                raise FormatError('limit', 'Too many English ending fields')
            key = f'endtitle-{number}'
            fields.append(attrs.Field('endtitle', number, 0, key, None, None))
            units.append(Unit(key, title[1]))
            spans.append((offset + title.start(1), offset + title.end(1), key))
        offset += len(physical)

    if attrs._layout(text, gaps + spans) != _LAYOUT:
        raise FormatError('structure', 'Unrecognized English wrap and ruby layout')
    attrs._check_values(fields, {u.key: u.source for u in units})
    positions = {key: left for left, _, key in gaps + spans}
    for field in fields:
        if field.reading_key:
            positions[field.reading_key] = positions[field.key]
    for unit in body.units:
        number = int(unit.key.split('-')[1])
        units.append(replace(unit, speaker=speakers.get(number)))
    # A stable sort keeps a ruby reading immediately after its base text.
    units.sort(key=lambda u: positions[u.key])
    return Document(body.format_id, raw, tuple(replace(u, order=i) for i, u in enumerate(units)),
                    _State(tuple(fields), tuple(sorted(spans)), body))


def render(document, edits, config):
    """Apply the already captured edits from kag_unicode and recheck all slots."""
    before = parse(document.raw, config)
    if document != before or document.state != before.state:
        raise FormatError('snapshot', 'Unexpected English wrap and ruby snapshot')
    rows = {unit.key for unit in before.state.body.units}
    values = {u.key: edits.get(u.key, u.source) for u in before.units}
    if not edits.keys() <= values.keys():
        raise FormatError('unknown_key', 'Unknown English wrap field')
    attrs._check_values(before.state.fields, values)
    changed = wrap.render(before.state.body, {k: v for k, v in edits.items() if k in rows}, config)
    # Dialogue edits move the ruby positions. Recompute them before applying
    # either half of the ruby pairs and the independent ending captions.
    middle = parse(changed, config)
    encoding = middle.state.body.state.encoding
    text, bom = wrap._decode(changed, encoding)
    for left, right, key in reversed(middle.state.spans):
        text = text[:left] + values[key] + text[right:]
    result = bom + text.encode(encoding)
    after = parse(result, config)
    if after.units != tuple(replace(u, source=values[u.key]) for u in before.units):
        raise FormatError('structure', 'The edit changed the speaker or control layout')
    return result
