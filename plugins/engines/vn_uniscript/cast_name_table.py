# SPDX-License-Identifier: GPL-3.0-only
"""Expose the exact English UniScript HUD/backlog display-name slots."""

from collections.abc import Mapping

from scriptneko.sdk import Document, FormatError, Unit



FORMAT = 'vn_uniscript:bustafellows-cast-name-table'
OPTIONS = {'variant': 'bustafellows-stock-en-display-name-lines-v1'}
DISPLAY = tuple(i for i in range(1, 83) if i not in (11, 13))
MEMBER = 'cast-names.txt'
LIMIT = 8192


class BustafellowsNames:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != OPTIONS:
            raise FormatError('config','Expected the exact English BUSTAFELLOWS display name table')

    def parse(self, raw, config):
        self.validate_config(config)
        if type(raw) is not bytes or not 0 < len(raw) <= LIMIT or raw.startswith(b'\xef\xbb\xbf'):
            raise FormatError('format','Expected an unmarked bounded BUSTAFELLOWS name table')
        try:
            values = raw.decode('utf8').split('\r\n')
        except UnicodeDecodeError as error:
            raise FormatError('encoding','Expected printable UTF-8 display names') from error
        if len(values) != 166 or values[-1] or any(not value.strip() or not value.isprintable() for value in values[:-1]):
            raise FormatError('layout','Expected 165 valid CRLF-terminated display slots')
        entries = tuple(values[:-1])
        if entries[10] != entries[157] or entries[12] != '???':
            raise FormatError('layout','The native player and hidden-name placeholders differ')
        return Document(FORMAT,raw,tuple(Unit(f'name-{i:03d}',entries[i-1],order=i-1) for i in DISPLAY),entries)

    def render(self, document, translations, config):
        if type(document) is not Document or not isinstance(translations, Mapping):
            raise FormatError('snapshot','Expected a native display name snapshot')
        baseline = self.parse(document.raw,config)
        if document != baseline or document.state != baseline.state:
            raise FormatError('snapshot','Name table differs from the captured document')
        edits = dict(translations)
        if edits.keys() - {unit.key for unit in baseline.units}:
            raise FormatError('key','Unknown or reserved display name index')
        entries = list(baseline.state)
        reserved = {entries[10], entries[12]}
        for unit in baseline.units:
            value = edits.get(unit.key,unit.source)
            if (type(value) is not str or not value.strip() or not value.isprintable()
                    or len(value)>128 or value in reserved):
                raise FormatError('literal','Display names must remain printable single lines distinct from runtime placeholders')
            entries[unit.order] = value
        raw = ('\r\n'.join(entries)+'\r\n').encode('utf8')
        if self.parse(raw,config).state != tuple(entries):
            raise FormatError('verify','Display name order changed during export')
        return raw

    def validate_physical_replacement(self, before, after):
        old, new = (self.parse(raw,OPTIONS) for raw in (before,after))
        edits = {unit.key:unit.source for unit in new.units if unit.source != old.state[unit.order]}
        if self.render(old,edits,OPTIONS) != after:
            raise FormatError('literal','Native display replacement changed a reserved or unrouted slot')
