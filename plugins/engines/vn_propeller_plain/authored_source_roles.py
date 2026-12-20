# SPDX-License-Identifier: GPL-3.0-only
"""Project per-line authored roles without naming an entire voice group."""

from collections.abc import Mapping
from dataclasses import replace
import re

from scriptneko.sdk import Document
from .msc import bounded_text, fail
from .publisher_cast import CONFIG, TokyoBabelMscPublisherCast

ID = 'vn_propeller_plain:msc-authored-source-roles'
VARIANT = 'tokyo-babel-en-authored-source-role-prefixes-v1'
NATIVE = TokyoBabelMscPublisherCast()
LABEL = r"(?:\?{2,8}|[A-Za-z][A-Za-z0-9 .’']{0,31})"
PREFIX = re.compile(fr'^\s*-({LABEL})-(?:/-({LABEL})-)?')
VOICE = re.compile(r'^Voice [A-Z]{3,4}$')
UNVOICED = ('tbzy007_b.msc', 'msc-000208', 'Sorami')
MEMBER = re.compile(r'[a-zA-Z0-9_]{1,48}\.msc')


def project(unit, member):
    label = PREFIX.match(unit.source)
    if label is None:
        return unit, ''
    roles = tuple(value.strip() for value in label.groups() if value is not None)
    suffix = unit.source[label.end():]
    if not bounded_text(suffix) or not any('?' not in value for value in roles):
        return unit, ''
    if not ((unit.speaker is not None and VOICE.fullmatch(unit.speaker))
            or (unit.speaker is None and (member, unit.key, roles[0]) == UNVOICED and len(roles) == 1)):
        return unit, ''
    return replace(unit, source=suffix, speaker=' / '.join(roles)), label[0]


class TokyoBabelAuthoredSourceRoles:
    api_version = 1
    version = '1.0.0'
    format_id = ID

    @staticmethod
    def validate_config(config):
        if (not isinstance(config, Mapping) or config.keys() != {'variant', 'member'}
                or config['variant'] != VARIANT or type(config['member']) is not str
                or not MEMBER.fullmatch(config['member'])):
            fail('config', 'Select one exact plain Tokyo Babel scenario member')

    def _project(self, raw, config):
        self.validate_config(config)
        native = NATIVE.parse(raw, CONFIG)
        pairs = tuple(project(unit, config['member']) for unit in native.units)
        units = tuple(unit for unit, _ in pairs)
        prefixes = tuple(prefix for _, prefix in pairs)
        return native, Document(self.format_id, raw, units, (native.state, prefixes))

    def parse(self, raw, config):
        _, projection = self._project(raw, config)
        return projection

    def render(self, document, replacements, config):
        if type(document) is not Document or not isinstance(replacements, Mapping):
            fail('contract', 'Authored MSC export requires one captured document and a target mapping')
        native, before = self._project(document.raw, config)
        if document != before or document.state != before.state:
            fail('snapshot', 'The captured MSC document differs from its authored role projection')
        native_targets, targets = {}, {}
        prefixes = dict(zip((unit.key for unit in before.units), before.state[1], strict=True))
        for key, value in replacements.items():
            if type(key) is not str or key not in prefixes or key in targets:
                fail('key', 'Only reviewed MSC dialogue keys are writable')
            if type(value) is not str or not bounded_text(value):
                fail('literal', 'Write an ordinary CP932 dialogue line')
            native_targets[key] = prefixes[key] + value
            targets[key] = value
        result = NATIVE.render(native, native_targets, CONFIG)
        fresh = self.parse(result, config)
        expected = tuple(replace(unit, source=targets.get(unit.key, unit.source)) for unit in before.units)
        if fresh.units != expected or fresh.state[1] != before.state[1]:
            fail('verify', 'The edited dialogue changed its authored role or native label')
        return result
