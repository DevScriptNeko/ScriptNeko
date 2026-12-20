# SPDX-License-Identifier: GPL-3.0-only
"""Static NekoNovel message-box argument literals, including punctuation."""
from collections.abc import Mapping
from dataclasses import dataclass
import re

from scriptneko.sdk import Document, FormatError, Unit

VARIANT = 'nekonovel-message-box-argument-v1'
LINE = re.compile(r'^메세지박스[ \t]+(?P<text>[^\r\n]+)$')

@dataclass(frozen=True)
class State:
    selected: tuple

class NKMessageBox:
    api_version = 1
    format_id = 'vn_nknoevl_extra:message-box'
    version = '1.0.0'

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT}:
            raise FormatError('config', 'Expected reviewed message-box command variant')

    def parse(self, raw, config):
        self.validate_config(config)
        if type(raw) is not bytes or not 3 < len(raw) <= 4*1024**2 or not raw.startswith(b'\xef\xbb\xbf'):
            raise FormatError('variant', 'Expected UTF-8 BOM NekoNovel scene')
        try: lines = raw[3:].decode('utf8').split('\r\n')
        except UnicodeError as error: raise FormatError('encoding', 'Expected UTF-8 scene') from error
        if any(len(line)>8192 or any(ch in line for ch in '\r\n\0') for line in lines):
            raise FormatError('layout', 'Expected bounded CRLF native scene lines')
        units, selected = [], []
        for ordinal, line in enumerate(lines):
            match = LINE.fullmatch(line)
            if match is None:
                continue
            text = match['text']
            if not text or text != text.strip():
                raise FormatError('text', 'Expected clean literal message-box argument')
            key = f'message-line-{ordinal+1:06d}'
            units.append(Unit(key, text, order=len(units)))
            selected.append((ordinal, key))
        if not units:
            raise FormatError('scope', 'No reviewed message-box literal in this source')
        return Document(self.format_id, raw, tuple(units), State(tuple(selected)))

    def render(self, document, replacements, config):
        self.validate_config(config)
        if type(document) is not Document or not isinstance(replacements, Mapping):
            raise FormatError('contract', 'Expected original message-box document and replacements')
        baseline = self.parse(document.raw, config)
        if document != baseline:
            raise FormatError('snapshot', 'Message-box document differs')
        originals = {u.key: u.source for u in baseline.units}
        if set(replacements) - set(originals):
            raise FormatError('key', 'Unknown message-box unit')
        lines = baseline.raw[3:].decode('utf8').split('\r\n')
        for ordinal, key in baseline.state.selected:
            target = replacements.get(key, originals[key])
            if target == originals[key]: continue
            if (type(target) is not str or not target or len(target) > 8192
                    or target != target.strip()
                    or any(ord(ch) < 32 or ch in '\x7f\x85\u2028\u2029' for ch in target)
                    or '{{' in target or '}}' in target or '//' in target):
                raise FormatError('text', 'Message-box replacement must be one safe literal line')
            match = LINE.fullmatch(lines[ordinal])
            if match is None or match['text'] != originals[key]:
                raise FormatError('snapshot', 'Message-box source command changed')
            lines[ordinal] = lines[ordinal][:match.start('text')] + target
        output = b'\xef\xbb\xbf' + '\r\n'.join(lines).encode('utf8')
        fresh = self.parse(output, config)
        if [(u.key,u.source) for u in fresh.units] != [(u.key,replacements.get(u.key,u.source)) for u in baseline.units]:
            raise FormatError('verify', 'Fresh message-box argument differs')
        return output
