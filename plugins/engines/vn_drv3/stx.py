# SPDX-License-Identifier: GPL-3.0-only
"""Independent append-only editing of one-table Danganronpa V3 STX text."""
from collections.abc import Mapping
import struct

from scriptneko.sdk import Document, FormatError, Unit

FORMAT = 'vn_drv3:stx'
VARIANT = 'drv3-pc-stxt-jpll-single-table-v1'
LIMIT = 16 * 1024**2


class StxText:
    api_version = 1
    version = '1.0.0'
    format_id = FORMAT

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT}:
            raise FormatError('config', 'Select the single-table Danganronpa V3 STX variant')

    def parse(self, raw, config):
        self.validate_config(config)
        if type(raw) is not bytes or not 32 <= len(raw) <= LIMIT or raw[:8] != b'STXTJPLL':
            raise FormatError('variant', 'Expected a bounded STXT/JPLL file')
        tables, offset = struct.unpack_from('<II', raw, 8)
        count, = struct.unpack_from('<I', raw, 20)
        data_start = offset + 8 * count
        if tables != 1 or offset != 32 or count > 65536 or data_start > len(raw):
            raise FormatError('bounds', 'Unsupported STX directory layout')
        units = []
        positions = {}
        strings = {}
        for index in range(count):
            position = offset + 8 * index
            identifier, start = struct.unpack_from('<II', raw, position)
            key = str(identifier)
            if key in positions or not data_start <= start <= len(raw) - 2 or start % 2:
                raise FormatError('bounds', 'Duplicate STX ID or invalid UTF-16 offset')
            positions[key] = position + 4
            if start not in strings:
                stop = start
                while stop + 2 <= len(raw) and raw[stop:stop + 2] != b'\0\0':
                    stop += 2
                if stop + 2 > len(raw):
                    raise FormatError('bounds', 'STX string is unterminated')
                try:
                    strings[start] = raw[start:stop].decode('utf-16-le')
                except UnicodeDecodeError as error:
                    raise FormatError('encoding', 'Invalid UTF-16 in STX string') from error
            units.append(Unit(key, strings[start], order=index))
        return Document(FORMAT, raw, tuple(units), positions)

    def render(self, document, translations, config):
        if type(document) is not Document or not isinstance(translations, Mapping):
            raise FormatError('contract', 'Expected an STX document and target mapping')
        canonical = self.parse(document.raw, config)
        if canonical != document:
            raise FormatError('snapshot', 'STX document differs from its source projection')
        targets = dict(translations)
        if targets.keys() - canonical.state.keys():
            raise FormatError('literal', 'Unknown STX string ID')
        if any(type(value) is not str or '\0' in value or len(value) > LIMIT // 2 for value in targets.values()):
            raise FormatError('literal', 'Invalid STX string target')
        output = bytearray(document.raw)
        for unit in canonical.units:
            key = unit.key
            value = targets.get(key, unit.source)
            if value == unit.source:
                continue
            try:
                encoded = value.encode('utf-16-le')
            except UnicodeEncodeError as error:
                raise FormatError('encoding', 'Invalid Unicode STX target') from error
            if len(output) + len(encoded) + 3 > LIMIT:
                raise FormatError('limit', 'Edited STX exceeds the native byte limit')
            if len(output) % 2:
                output.append(0)
            struct.pack_into('<I', output, canonical.state[key], len(output))
            output.extend(encoded)
            output.extend(b'\0\0')
        return bytes(output)
