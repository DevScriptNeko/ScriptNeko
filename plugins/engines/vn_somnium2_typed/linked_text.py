# SPDX-License-Identifier: GPL-3.0-only
"""Exact No Sleep locale text projection with an immutable native actor sidecar."""

from collections.abc import Mapping
from dataclasses import replace
import json
import re
from struct import Struct

from scriptneko.sdk import Document, FormatError

from .binary import LIMIT
from .format import LINES_VARIANT, NoSleepTextFormat

ID = 'vn_somnium2_typed:linked-text'
CONFIG = {'variant': 'nosleep-native-psynca-actor-text-v1'}
BASE = {'variant': LINES_VARIANT}
MAGIC = b'SNNSLNK1'
HEADER = Struct('<8sI')
MAX_ACTOR_DATA = 256 * 1024
MAX_DOC = LIMIT + MAX_ACTOR_DATA + HEADER.size
KEY = re.compile(r'[0-9]{3}_[0-9]{3}\Z')


def fail(code, message):
    raise FormatError(code, message)


def projection(raw, links):
    encoded = json.dumps(sorted(links.items()), ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    if len(encoded) > MAX_ACTOR_DATA or not 0 < len(raw) <= LIMIT:
        fail('limit', 'No Sleep actor-linked text exceeds its projection bounds')
    return HEADER.pack(MAGIC, len(encoded)) + encoded + raw


def split(raw):
    if type(raw) is not bytes or not HEADER.size + 1 < len(raw) <= MAX_DOC:
        fail('limit', 'No Sleep requires a bounded actor-linked text projection')
    tag, size = HEADER.unpack_from(raw)
    end = HEADER.size + size
    if tag != MAGIC or not 2 <= size <= MAX_ACTOR_DATA or not end < len(raw):
        fail('layout', 'No Sleep actor projection envelope is invalid')
    try:
        rows = json.loads(raw[HEADER.size:end].decode('utf-8'))
    except (ValueError, RecursionError) as error:
        raise FormatError('layout', 'No Sleep native actor index is not valid JSON') from error
    if type(rows) is not list or len(rows) > 10000:
        fail('limit', 'No Sleep actor index exceeds its entry bounds')
    labels = {}
    for row in rows:
        if (type(row) is not list or len(row) != 2 or type(row[0]) is not str or not KEY.fullmatch(row[0])
                or row[0] in labels or type(row[1]) is not str or not 1 <= len(row[1]) <= 128
                or not row[1].isprintable()):
            fail('layout', 'No Sleep native actor index record is invalid')
        labels[row[0]] = row[1]
    return raw[end:], labels


class LinkedText:
    api_version = 1
    format_id = ID
    version = '1.0.0'

    def __init__(self):
        self.base = NoSleepTextFormat()

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            fail('config', 'Select the exact native No Sleep actor-linked text projection')

    def parse(self, raw, config):
        self.validate_config(config)
        native, labels = split(raw)
        source = self.base.parse(native, BASE)
        keys = {item[1] for item in source.state.entries}
        if labels.keys() - keys:
            fail('layout', 'No Sleep actor index references an unqualified text key')
        units = tuple(replace(unit, speaker=labels.get(label))
                      for unit, (_, label) in zip(source.units, source.state.entries, strict=True))
        return Document(self.format_id, raw, units, (source, tuple(sorted(labels.items()))))

    def render(self, document, replacements, config):
        if type(document) is not Document or not isinstance(replacements, Mapping):
            fail('contract', 'No Sleep actor-linked text needs its original snapshot')
        baseline = self.parse(document.raw, config)
        if baseline != document or baseline.state != document.state:
            fail('snapshot', 'No Sleep actor-linked source snapshot changed')
        source, labels = baseline.state
        candidate = self.base.render(source, dict(replacements), BASE)
        if candidate == source.raw:
            return document.raw
        result = projection(candidate, dict(labels))
        fresh = self.parse(result, config)
        expected = [(u.key, replacements.get(u.key, u.source), u.speaker) for u in baseline.units]
        if [(u.key, u.source, u.speaker) for u in fresh.units] != expected:
            fail('verify', 'No Sleep edited text or original character link differs')
        return result
