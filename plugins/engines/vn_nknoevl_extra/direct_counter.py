# SPDX-License-Identifier: GPL-3.0-only
"""Exact native CG gallery page-label literals in two Lucy system scripts."""
from collections.abc import Mapping
from dataclasses import dataclass
import re

from scriptneko.sdk import Document, FormatError, Unit

VARIANT = 'nekonovel-gallery-page-label-v1'
LINE = re.compile(r'^(?P<prefix>라벨 페이지번호 938 658 255 255 255 255 )(?P<text>[^\r\n]+)$')

@dataclass(frozen=True)
class State:
    ordinal: int
    prefix: str

class NKGalleryPageLabel:
    api_version = 1
    format_id = 'vn_nknoevl_extra:gallery-page-label'
    version = '1.0.0'

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT}:
            raise FormatError('config', 'Expected exact gallery page-label variant')

    def parse(self, raw, config):
        self.validate_config(config)
        if type(raw) is not bytes or not 3 < len(raw) <= 4*1024**2 or not raw.startswith(b'\xef\xbb\xbf'):
            raise FormatError('variant', 'Expected UTF-8 BOM scene')
        try: lines = raw[3:].decode('utf8').split('\r\n')
        except UnicodeError as error: raise FormatError('encoding', 'Expected UTF-8 scene') from error
        if any(len(line)>8192 or any(ch in line for ch in '\r\n\0') for line in lines):
            raise FormatError('layout', 'Expected bounded CRLF native scene lines')
        found = [(i, m) for i,line in enumerate(lines) if (m := LINE.fullmatch(line))]
        if len(found) != 1:
            raise FormatError('scope', 'Expected one exact gallery page label')
        ordinal, match = found[0]
        key = f'page-label-line-{ordinal+1:06d}'
        return Document(self.format_id, raw, (Unit(key, match['text'], order=0),),
            State(ordinal, match['prefix']))

    def render(self, document, replacements, config):
        self.validate_config(config)
        if type(document) is not Document or not isinstance(replacements, Mapping):
            raise FormatError('contract', 'Expected original gallery label document')
        original = self.parse(document.raw, config)
        if document != original:
            raise FormatError('snapshot', 'Gallery label source differs')
        key = original.units[0].key
        if set(replacements) - {key}:
            raise FormatError('key', 'Unknown gallery label unit')
        target = replacements.get(key, original.units[0].source)
        if target == original.units[0].source:
            return original.raw
        if (type(target) is not str or not 1 <= len(target) <= 64
                or target != target.strip() or '{{' in target or '}}' in target
                or '//' in target or any(ord(ch) < 32 or ch in '\x7f\x85\u2028\u2029' for ch in target)):
            raise FormatError('text', 'Gallery label must remain one safe literal line')
        lines = original.raw[3:].decode('utf8').split('\r\n')
        baseline_lines = tuple(lines)
        lines[original.state.ordinal] = original.state.prefix + target
        output = b'\xef\xbb\xbf' + '\r\n'.join(lines).encode('utf8')
        fresh = self.parse(output, config)
        if (fresh.units[0].source != target or fresh.units[0].key != key or any(
            a != b for i,(a,b) in enumerate(zip(baseline_lines, lines)) if i != original.state.ordinal)):
            raise FormatError('verify', 'Gallery label native line differs')
        return output
