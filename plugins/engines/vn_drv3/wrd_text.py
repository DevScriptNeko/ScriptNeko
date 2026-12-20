# SPDX-License-Identifier: GPL-3.0-only
"""Edit the inline UTF-16 text section of the verified PC WRD layout."""
from collections.abc import Mapping
from struct import Struct

from scriptneko.sdk import Document, FormatError, Unit
from .wrd_speakers import direct_speaker_links

HEADER = Struct('<4H6I')
FORMAT = 'vn_drv3:wrd-inline-text'
VARIANT = 'drv3-pc-wrd-inline-text-v1'
MAX_BYTES = 16 * 1024**2


def string_records(raw, start, limit, count, encoding):
    terminator = bytes(2 if encoding == 'utf-16-le' else 1)
    cursor = start
    for _ in range(count):
        record_start = cursor
        length = 0
        for shift in range(0, 35, 7):
            if cursor >= limit:
                raise ValueError('WRD string length exceeds its section')
            byte = raw[cursor]
            cursor += 1
            length |= (byte & 127) << shift
            if byte < 128:
                break
        else:
            raise ValueError('WRD string length is invalid')
        end = cursor + length
        if end + len(terminator) > limit or raw[end:end + len(terminator)] != terminator:
            raise ValueError('WRD string is missing its terminator')
        text = raw[cursor:end].decode(encoding)
        cursor = end + len(terminator)
        yield record_start, cursor, text


def header_fields(raw):
    if type(raw) is not bytes or not HEADER.size <= len(raw) <= MAX_BYTES:
        raise ValueError('WRD document size is outside the supported range')
    fields = HEADER.unpack_from(raw)
    _, labels, _, branches, _, command_end, label_offsets, label_names, param_at, text_at = fields
    if not HEADER.size <= command_end <= label_offsets <= label_names <= param_at <= (text_at or len(raw)) <= len(raw):
        raise ValueError('WRD section offsets are not ordered')
    if (command_end - HEADER.size) % 2 or command_end + 4 * branches > label_offsets or label_offsets + 2 * labels > label_names:
        raise ValueError('WRD command or offset table extent is invalid')
    return fields


def encode_record(value):
    if type(value) is not str or '\0' in value or len(value) > 1000000:
        raise FormatError('literal', 'Invalid WRD string target')
    try:
        payload = value.encode('utf-16-le')
    except UnicodeEncodeError as error:
        raise FormatError('encoding', 'Invalid Unicode WRD target') from error
    size = len(payload)
    length = bytearray()
    while size >= 128:
        length.append((size & 127) | 128)
        size >>= 7
    length.append(size)
    return bytes(length) + payload + b'\0\0'


class WrdInlineText:
    api_version = 1
    version = '1.0.0'
    format_id = FORMAT

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT}:
            raise FormatError('config', 'Select the Danganronpa V3 PC inline WRD variant')

    def parse(self, raw, config):
        self.validate_config(config)
        try:
            fields = header_fields(raw)
            count, _, parameter_count, *_, parameter_at, text_at = fields
            records = tuple(string_records(raw, text_at, len(raw), count, 'utf-16-le')) if text_at else ()
            parameters = [value for _, _, value in string_records(raw, parameter_at, text_at, parameter_count, 'ascii')] if text_at else []
            speakers = direct_speaker_links(raw, fields, parameters)
        except ValueError as error:
            raise FormatError('variant', str(error)) from error
        units = tuple(Unit(str(i), value, speaker=speakers.get(i), order=i) for i, (_, _, value) in enumerate(records))
        return Document(FORMAT, raw, units, (text_at, records))

    def render(self, document, translations, config):
        if type(document) is not Document or not isinstance(translations, Mapping):
            raise FormatError('contract', 'Expected a WRD document and target mapping')
        original = self.parse(document.raw, config)
        if original != document:
            raise FormatError('snapshot', 'WRD document differs from its source projection')
        targets = dict(translations)
        if targets.keys() - {unit.key for unit in original.units}:
            raise FormatError('literal', 'Unknown WRD string ID')
        if not targets:
            return original.raw
        text_at, records = original.state
        output = bytearray(original.raw[:text_at])
        end = text_at
        for unit, (start, end, value) in zip(original.units, records, strict=True):
            edited = targets.get(unit.key, value)
            data = original.raw[start:end] if edited == value else encode_record(edited)
            if len(output) + len(data) > MAX_BYTES:
                raise FormatError('limit', 'Edited WRD exceeds the document size limit')
            output.extend(data)
        if len(output) + len(original.raw) - end > MAX_BYTES:
            raise FormatError('limit', 'Edited WRD exceeds the document size limit')
        output.extend(original.raw[end:])
        return bytes(output)
