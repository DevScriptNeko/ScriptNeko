# SPDX-License-Identifier: GPL-3.0-only
"""Edit the separate lines of reviewed plain CP932 ShowMessage operands."""

from collections.abc import Mapping
import re

from .literal_runs import BgiLiteralRuns, Run
from .scenario import _literal, fail

_SLOT_LIST = re.compile(r"[0-9a-f]{8}(?:,[0-9a-f]{8}){0,15}")
_SPACE = ' \u3000'


class BgiStrictLineFeedRuns(BgiLiteralRuns):
    format_id = 'vn_bgi:scenario1-strict-line-feed'

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or set(config) != {'variant', 'envelope', 'line_feed_slots'}:
            fail('config', 'Supply the explicit native ShowMessage line-feed offsets')
        BgiLiteralRuns.validate_config({key: config[key] for key in ('variant', 'envelope')})
        slots = config['line_feed_slots']
        if type(slots) is not str or _SLOT_LIST.fullmatch(slots) is None:
            fail('config', 'Invalid native ShowMessage line-feed offsets')
        positions = slots.split(',')
        if positions != sorted(set(positions)) or any(int(position, 16) % 4 for position in positions):
            fail('config', 'Native ShowMessage line-feed offsets must be unique, aligned and sorted')

    def parts(self, text, raw, relative, config):
        if f'{relative:08x}' not in config['line_feed_slots'].split(','):
            return super().parts(text, raw, relative, config)

        lines = text.split('\n')
        if len(lines) < 2 or text.encode('cp932', errors='strict') != raw:
            return ()
        if any(line and not _literal(line) for line in lines):
            return ()

        parts, start = [], 0
        for line in lines:
            core = line.strip(_SPACE)
            if core:
                prefix = line[:len(line) - len(line.lstrip(_SPACE))]
                left = start + len(prefix.encode('cp932'))
                right = left + len(core.encode('cp932'))
                key = f'message-{relative:08x}-part-{len(parts):03d}'
                parts.append((Run(key, left, right), core))
            start += len(line.encode('cp932')) + 1
        return tuple(parts)

    def parse(self, raw, config):
        document = super().parse(raw, config)
        expected = {f'message-{slot}-part-000' for slot in config['line_feed_slots'].split(',')}
        if not expected.issubset({unit.key for unit in document.units}):
            fail('structure', 'A reviewed ShowMessage line-feed operand is missing or changed shape')
        return document
