# SPDX-License-Identifier: GPL-3.0-only
"""Preserve physical line indices in the BUSTAFELLOWS news display table."""
from collections.abc import Mapping
from dataclasses import dataclass

from scriptneko.sdk import Document, FormatError, Unit

FORMAT = 'vn_uniscript:bustafellows-telop'
OPTIONS = {'variant': 'bustafellows-indexed-news-lines'}
BOM = b'\xef\xbb\xbf'


@dataclass(frozen=True)
class Lines:
    bom: bytes
    values: tuple[str, ...]


class BustafellowsTelop:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != OPTIONS:
            raise FormatError('config', 'Select the exact BUSTAFELLOWS news table layout')

    def parse(self, raw, config):
        self.validate_config(config)
        if type(raw) is not bytes or not 0 < len(raw) <= 64 * 1024:
            raise FormatError('limit', 'News table requires bounded UTF-8 data')
        bom = BOM if raw.startswith(BOM) else b''
        try:
            pieces = raw[len(bom):].decode('utf8').split('\r\n')
        except UnicodeError as error:
            raise FormatError('encoding', 'News table requires UTF-8') from error
        if len(pieces) != 24 or pieces[-1] or any(not line or not line.isprintable() for line in pieces[:-1]):
            raise FormatError('layout', 'News table requires exactly 23 printable CRLF-terminated lines')
        values = tuple(pieces[:-1])
        units = tuple(Unit(f'news-{i+1:02d}', line, order=i) for i, line in enumerate(values))
        return Document(FORMAT, raw, units, Lines(bom, values))

    def render(self, document, translations, config):
        if type(document) is not Document or type(document.state) is not Lines or not isinstance(translations, Mapping):
            raise FormatError('snapshot', 'Expected the original indexed news table')
        baseline = self.parse(document.raw, config)
        if document != baseline or document.state != baseline.state:
            raise FormatError('snapshot', 'News table snapshot changed')
        edits = dict(translations)
        if edits.keys() - {unit.key for unit in baseline.units}:
            raise FormatError('key', 'Unknown news line index')
        output = []
        for unit in baseline.units:
            value = edits.get(unit.key, unit.source)
            if type(value) is not str or not value.strip() or not value.isprintable() or len(value) > 2048:
                raise FormatError('literal', 'Each news value must remain one nonempty printable line')
            output.append(value)
        body = baseline.state.bom + ('\r\n'.join(output) + '\r\n').encode('utf8')
        if tuple(output) != self.parse(body, config).state.values:
            raise FormatError('verify', 'News line order changed during export')
        return body
