# SPDX-License-Identifier: GPL-3.0-only
"""Fixed-span NeXAS MEK descriptions for the qualified Baldr Sky edition."""
from collections.abc import Mapping
import re
from struct import Struct

from scriptneko.sdk import Document, FormatError, Unit

HEADER = Struct('<6I')
CODEC = 'vn_nexas:baldr-mek-description'
CONFIG = {'variant': 'baldr-cp932-fixed-description-v1'}
KEY = 'description'
RESERVED = re.compile(r'[\x00-\x1f\x7f<>\[\]{}%#\\|~^]')


def parse(raw):
    if type(raw) is not bytes or not 112 <= len(raw) <= 1024 * 1024:
        raise FormatError('limit', 'Expected a bounded native MEK member')
    start, settings, *body = HEADER.unpack_from(raw)
    boundaries = (start, settings, *body, len(raw))
    if start != HEADER.size or any(right <= left for left, right in zip(boundaries, boundaries[1:])):
        raise FormatError('structure', 'Native MEK sections do not close in order')
    cursor, text_fields = start, []
    for _ in range(5):
        terminator = raw.find(b'\0', cursor, settings)
        if terminator < 0:
            raise FormatError('structure', 'MEK prefix text is not NUL terminated')
        try:
            text = raw[cursor:terminator].decode('cp932', 'strict')
        except UnicodeError as error:
            raise FormatError('encoding', 'MEK text is not CP932') from error
        text_fields.append((cursor, terminator, text))
        cursor = terminator + 1
    if settings - cursor != 88 or raw[settings:settings + 4] != b'\xff' * 4:
        raise FormatError('structure', 'MEK prefix does not match the qualified edition')
    return tuple(text_fields)


class MekDescription:
    api_version = 1
    version = '1.0.0'
    format_id = CODEC

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            raise FormatError('config', 'Select the pinned MEK fixed-length description format')

    def parse(self, raw, config):
        self.validate_config(config)
        start, end, text = parse(raw)[-1]
        if RESERVED.search(text):
            raise FormatError('syntax', 'Native MEK description contains a control marker')
        units = (Unit(KEY, text),) if text.strip() else ()
        return Document(CODEC, raw, units, (start, end))

    def render(self, document, translations, config):
        before = self.parse(document.raw, config)
        if before != document or not isinstance(translations, Mapping) or set(translations) - {u.key for u in before.units}:
            raise FormatError('contract', 'Invalid source snapshot or description key')
        if not translations:
            return document.raw
        target = translations[KEY]
        if type(target) is not str or not target.strip() or RESERVED.search(target):
            raise FormatError('syntax', 'MEK description must remain literal and nonempty')
        start, end = before.state
        try:
            encoded = target.encode('cp932', 'strict')
            if encoded.decode('cp932') != target:
                raise UnicodeError('Must round trip through CP932')
        except UnicodeError as error:
            raise FormatError('encoding', 'MEK target does not round trip through CP932') from error
        if len(encoded) != end - start:
            raise FormatError('limit', 'MEK description must retain the original encoded length')
        return before.raw[:start] + encoded + before.raw[end:]
