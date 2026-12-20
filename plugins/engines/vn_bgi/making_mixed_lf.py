# SPDX-License-Identifier: GPL-3.0-only
"""Expose proven CP932 prose while leaving terminal LF companions opaque."""

from collections.abc import Mapping
import re

from .literal_runs import BgiLiteralRuns, Run
from .scenario import MAX_OPAQUE_SUFFIX, _literal, fail
from .strict_line_feed import BgiStrictLineFeedRuns


SLOT_LIST = re.compile(r'[0-9a-f]{8}(?:,[0-9a-f]{8}){0,15}')
SPACE = ' \u3000'
OPAQUE_FOOTER = re.compile(r'\[[^\[\]\n\r]{1,48}\]')
GROUPS = ('line_feed_slots', 'terminal_angle_slots', 'opaque_last_line_slots')


class MakingMixedLineFeed(BgiStrictLineFeedRuns):
    format_id = 'vn_bgi:scenario1-making-mixed-line-feed'

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or set(config) != {'variant', 'envelope', *GROUPS}:
            fail('config', 'Supply the exact Making*Lovers terminal message offsets')
        BgiLiteralRuns.validate_config({key: config[key] for key in ('variant', 'envelope')})
        seen = set()
        for key in GROUPS:
            value = config[key]
            if type(value) is not str or value and SLOT_LIST.fullmatch(value) is None:
                fail('config', 'Invalid Making*Lovers message offset list')
            positions = value.split(',') if value else []
            if positions != sorted(set(positions)) or any(int(position, 16) % 4 for position in positions):
                fail('config', 'Making*Lovers message offsets must be unique, aligned and sorted')
            if seen.intersection(positions):
                fail('config', 'A Making*Lovers message cannot use multiple terminal policies')
            seen.update(positions)
        if not config['terminal_angle_slots'] and not config['opaque_last_line_slots']:
            fail('config', 'Select at least one reviewed mixed line-feed message')

    def parts(self, text, raw, relative, config):
        slot = f'{relative:08x}'
        terminal_angle = slot in config['terminal_angle_slots'].split(',')
        opaque_line = slot in config['opaque_last_line_slots'].split(',')
        if not terminal_angle and not opaque_line:
            return super().parts(text, raw, relative, config)
        if '\n' not in text or text.encode('cp932', errors='strict') != raw:
            return ()
        if terminal_angle:
            body = text.rstrip(' <')
            suffix = text[len(body):]
            if suffix.count('<') != 1 or len(suffix) > MAX_OPAQUE_SUFFIX or '<' in body:
                return ()
        else:
            body, footer = text.rsplit('\n', maxsplit=1)
            if not OPAQUE_FOOTER.fullmatch(footer.strip(SPACE)) or not _literal(footer.strip(SPACE)[1:-1]):
                return ()
        parts, start = [], 0
        for line in body.split('\n'):
            core = line.strip(SPACE)
            if core:
                if not _literal(core):
                    return ()
                prefix = line[:len(line) - len(line.lstrip(SPACE))]
                left = start + len(prefix.encode('cp932'))
                right = left + len(core.encode('cp932'))
                key = f'message-{relative:08x}-part-{len(parts):03d}'
                parts.append((Run(key, left, right), core))
            start += len(line.encode('cp932')) + 1
        return tuple(parts)

    def parse(self, raw, config):
        document = BgiLiteralRuns.parse(self, raw, config)
        expected = {f'message-{slot}-part-000' for key in GROUPS for slot in config[key].split(',') if slot}
        if not expected.issubset({unit.key for unit in document.units}):
            fail('structure', 'A reviewed Making*Lovers mixed line-feed operand is missing or changed shape')
        return document
