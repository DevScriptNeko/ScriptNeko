"""English KAG branches inside exact SeaBed Unity TextAsset objects.

SPDX-License-Identifier: GPL-3.0-only
"""
from collections.abc import Mapping
from dataclasses import dataclass, replace
import struct

from scriptneko.sdk import Document, FormatError

from .scenario import KagScenario

FORMAT = 'vn_kirikiri:seabed-kag-textasset'
VARIANT = 'seabed-en-textasset-v1'
MAX_NAME = 4096
MAX_BODY = 2 * 1024 * 1024
BRANCHES = (
    '[if exp="kag.FBFPrepareLanguage() == 0"]',
    '[elsif exp="kag.FBFPrepareLanguage() == 2"]',
    '[elsif exp="kag.FBFPrepareLanguage() == 3"]',
    '[elsif exp="kag.FBFPrepareLanguage() == 4"]',
    '[else]',
    '[endif]',
)
KAG_CONFIG = {'variant': 'kag-text-v1', 'encoding': 'utf-16-le'}


def fail(code, message):
    raise FormatError(code, message)


def textasset(raw):
    if type(raw) is not bytes or not 8 <= len(raw) <= MAX_NAME + MAX_BODY + 16:
        fail('limit', 'TextAsset exceeds its native byte budget')

    def field(start, maximum):
        if start + 4 > len(raw):
            fail('native', 'Truncated SeaBed TextAsset')
        length, = struct.unpack_from('<I', raw, start)
        end = start + 4 + length
        padded = (end + 3) & ~3
        if length > maximum or padded > len(raw) or any(raw[end:padded]):
            fail('native', 'SeaBed TextAsset has invalid length or padding')
        return raw[start + 4:end], padded

    name, start = field(0, MAX_NAME)
    body, end = field(start, MAX_BODY)
    if not name or not body.startswith(b'\xff\xfe') or end != len(raw):
        fail('native', 'Expected a named UTF-16LE SeaBed TextAsset')
    try:
        native_name = name.decode('utf8', 'strict')
    except UnicodeError as error:
        raise FormatError('encoding', 'Invalid UTF-8 TextAsset name') from error
    if any(ord(char) < 32 or ord(char) == 127 for char in native_name):
        fail('native', 'Invalid native TextAsset name')
    return raw[:start], body


def english_lines(text):
    branches, candidate = 0, []
    admitted = set()
    for number, physical in enumerate(text.splitlines(), 1):
        line = physical.strip()
        if line == BRANCHES[0]:
            branches, candidate = 1, []
            continue
        if not branches:
            continue
        if line == BRANCHES[branches]:
            branches += 1
            if branches == len(BRANCHES):
                admitted.update(candidate)
                branches, candidate = 0, []
        elif line.startswith(('[if ', '[elsif ', '[else', '[endif', '@if', '@elsif', '@else', '@endif')):
            branches, candidate = 0, []
        elif branches == 1:
            candidate.append(number)
    return admitted


class EnglishScenario(KagScenario):
    @staticmethod
    def _tag(text, start):
        if text.startswith(('[「]', '[」]'), start):
            return start + 3, 'quote'
        return KagScenario._tag(text, start)

    def parse(self, raw, config):
        baseline = super().parse(raw, config)
        lines = english_lines(baseline.state.text)
        units = tuple(replace(unit, order=i) for i, unit in enumerate(
            unit for unit in baseline.units if int(unit.key.split('-')[1]) in lines
        ))
        keys = {unit.key for unit in units}
        spans = tuple(span for span in baseline.state.spans if span[0] in keys)
        return replace(baseline, units=units, state=replace(baseline.state, spans=spans))


@dataclass(frozen=True)
class Snapshot:
    prefix: bytes
    scenario: Document


class SeaBedKagTextAsset:
    api_version = 1
    version = '1.0.0'
    format_id = FORMAT

    def __init__(self):
        self.scenario = EnglishScenario()

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT}:
            fail('config', 'Select the exact SeaBed English branch variant')

    def parse(self, raw, config):
        self.validate_config(config)
        prefix, body = textasset(raw)
        doc = self.scenario.parse(body, KAG_CONFIG)
        return Document(FORMAT, raw, doc.units, Snapshot(prefix, doc))

    def render(self, document, translations, config):
        if type(document) is not Document:
            fail('snapshot', 'Expected an inspected SeaBed TextAsset')
        raw = document.raw
        before = self.parse(raw, config)
        if document != before:
            fail('snapshot', 'SeaBed TextAsset differs from its original projection')
        changed = self.scenario.render(before.state.scenario, translations, KAG_CONFIG)
        if document != before:
            fail('snapshot', 'SeaBed TextAsset changed while reading translations')
        if changed == before.state.scenario.raw:
            return raw
        if len(changed) > MAX_BODY:
            fail('limit', 'SeaBed TextAsset replacement exceeds its byte budget')
        prefix = before.state.prefix
        output = prefix + struct.pack('<I', len(changed)) + changed + bytes((-len(changed)) % 4)
        fresh = self.parse(output, config)
        if fresh.state.prefix != prefix:
            fail('native', 'SeaBed edit changed the original TextAsset name')
        return output
