# SPDX-License-Identifier: GPL-3.0-only
"""Canonical local speaker context for editable percent-key table views."""
from collections.abc import Mapping
from dataclasses import dataclass, replace
import json
import re
import struct

from scriptneko.sdk import Document, FormatError

from .table import LocalizedTable, VARIANT as TABLE, MAX_BYTES, MAX_UNITS

FORMAT = 'vn_gamemaker_red_strings:percent-scene-table'
VARIANT = 'utf8-percent-key-tab-scene-links-v1'
CONFIG = {'variant': VARIANT}
TABLE_CONFIG = {'variant': TABLE}
MAGIC = b'SNREDSPK\x01'
MAX_LINK_BYTES = 512 * 1024
KEY = re.compile(r'[A-Za-z0-9_.-]{1,120}\Z')
SPEAKER = re.compile(r'[A-Za-z0-9_]{1,40}\Z')


@dataclass(frozen=True)
class State:
    header: bytes
    inner: Document


def header(links):
    encoded = json.dumps(links, sort_keys=True, ensure_ascii=True, separators=(',', ':')).encode('ascii')
    if len(encoded) > MAX_LINK_BYTES:
        raise FormatError('limit', 'Scene speaker metadata exceeds its bound')
    return MAGIC + struct.pack('<I', len(encoded)) + encoded


def split(raw):
    start = len(MAGIC) + 4
    if type(raw) is not bytes or not start < len(raw) <= start + MAX_LINK_BYTES + MAX_BYTES or not raw.startswith(MAGIC):
        raise FormatError('variant', 'Expected bounded percent table with local scene metadata')
    length, = struct.unpack_from('<I', raw, len(MAGIC))
    end = start + length
    if not 2 <= length <= MAX_LINK_BYTES or not end < len(raw):
        raise FormatError('layout', 'Invalid scene metadata length')
    try:
        links = json.loads(raw[start:end].decode('ascii'))
    except (UnicodeError, ValueError, RecursionError) as error:
        raise FormatError('layout', 'Invalid scene speaker metadata') from error
    if (type(links) is not dict
            or any(KEY.fullmatch(key) is None or type(value) is not str or SPEAKER.fullmatch(value) is None
                   for key, value in links.items()) or header(links) != raw[:end]):
        raise FormatError('layout', 'Invalid or noncanonical scene speaker metadata')
    return raw[:end], links, raw[end:]


class SceneTable:
    api_version = 1
    version = '1.0.0'
    format_id = FORMAT

    def __init__(self, cancellation=None):
        self.table = LocalizedTable(cancellation)

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            raise FormatError('config', 'Select the explicit percent-table scene-linked variant')

    def parse(self, raw, config):
        self.validate_config(config)
        prefix, links, data = split(raw)
        doc = self.table.parse(data, TABLE_CONFIG)
        if links.keys() - {unit.key for unit in doc.units}:
            raise FormatError('layout', 'Scene speaker metadata references an unselected table key')
        units = tuple(replace(unit, speaker=links.get(unit.key)) for unit in doc.units)
        return Document(FORMAT, raw, units, State(prefix, doc), doc.diagnostics)

    def render(self, document, replacements, config):
        if type(document) is not Document or not isinstance(replacements, Mapping):
            raise FormatError('snapshot', 'Expected the original scene-linked table snapshot')
        raw = document.raw
        changes = {}
        for key, value in replacements.items():
            if type(key) is not str or key in changes or len(changes) >= MAX_UNITS:
                raise FormatError('mapping', 'Invalid scene-linked translation mapping')
            changes[key] = value
        fresh = self.parse(raw, config)
        if document.raw is not raw or document != fresh or type(document.state) is not State or document.state != fresh.state:
            raise FormatError('snapshot', 'Scene-linked table or metadata changed')
        data = self.table.render(fresh.state.inner, changes, TABLE_CONFIG)
        return fresh.state.header + data
