"""Deduplicated data-only Yarn table bundle; never interprets game code.

One virtual document groups identical line IDs across pinned native tables.
Conflicting or protected occurrences make the entire ID read-only.
SPDX-License-Identifier: GPL-3.0-only
"""
from collections import OrderedDict
from dataclasses import dataclass
import re
import struct

from scriptneko.sdk import Diagnostic, Document, FormatError, Unit
from .csv_literals import rows
from .freeze import configuration as capture_config, mapping as capture_map
from .snapshot import same
from .yarn_textasset import YarnTextAsset, VARIANT as YARN, LINE_ID, plain

FORMAT = 'vn_unity_container:yarn-bundle'
VARIANT = 'unity2020-yarn-deduplicated-en-us-v1'
MAGIC = b'SNYARN1\x00'
MAX_MEMBERS, MAX_BODY, MAX_TOTAL = 128, 2 * 1024**2, 64 * 1024**2
MAX_GROUPS, MAX_OCCURRENCES = 100000, 200000
KEY = re.compile(r'object-[0-9]{6}\Z')


def fail(code, message): raise FormatError(code, message)


def pack(entries):
    if type(entries) is not tuple or not 1 <= len(entries) <= MAX_MEMBERS:
        fail('limit', 'Yarn bundle requires a bounded member tuple')
    result, seen = bytearray(MAGIC + struct.pack('<I', len(entries))), set()
    for pair in entries:
        if type(pair) is not tuple or len(pair) != 2: fail('bundle', 'Invalid Yarn bundle entry')
        key, raw = pair
        if (type(key) is not str or KEY.fullmatch(key) is None or key in seen
                or type(raw) is not bytes or len(raw) > MAX_BODY):
            fail('bundle', 'Invalid or duplicate Yarn bundle member')
        seen.add(key); encoded = key.encode('ascii')
        result += struct.pack('<H', len(encoded)) + encoded + struct.pack('<I', len(raw)) + raw
        if len(result) > MAX_TOTAL: fail('limit', 'Yarn bundle exceeds its byte budget')
    return bytes(result)


def unpack(raw):
    if type(raw) is not bytes or len(raw) > MAX_TOTAL or len(raw) < 12 or raw[:8] != MAGIC:
        fail('bundle', 'Unsupported Yarn bundle')
    count = struct.unpack_from('<I', raw, 8)[0]
    if not 1 <= count <= MAX_MEMBERS: fail('limit', 'Yarn bundle member count is invalid')
    offset, entries, seen = 12, [], set()
    for _ in range(count):
        if len(raw) - offset < 2: fail('bundle', 'Truncated member key length')
        size = struct.unpack_from('<H', raw, offset)[0]; offset += 2
        if size != 13 or len(raw) - offset < size + 4: fail('bundle', 'Invalid member key')
        try: key = raw[offset:offset+size].decode('ascii', 'strict')
        except UnicodeError as error: raise FormatError('bundle', 'Invalid member key') from error
        offset += size
        body_size = struct.unpack_from('<I', raw, offset)[0]; offset += 4
        if KEY.fullmatch(key) is None or key in seen or body_size > MAX_BODY or body_size > len(raw) - offset:
            fail('bundle', 'Invalid member extent or duplicate key')
        seen.add(key); entries.append((key, raw[offset:offset+body_size])); offset += body_size
    if offset != len(raw): fail('bundle', 'Unknown bytes after Yarn bundle')
    return tuple(entries)


@dataclass(frozen=True)
class Group:
    key: str
    source: str
    occurrences: tuple


@dataclass(frozen=True)
class Snapshot:
    entries: tuple
    groups: tuple
    protected_groups: int


class YarnBundleFormat:
    api_version, version, format_id = 1, '1.0.0', FORMAT

    @staticmethod
    def validate_config(config):
        try: cfg = capture_config(config)
        except ValueError as error: raise FormatError('config', 'Invalid Yarn bundle config') from error
        if dict(cfg) != {'variant': VARIANT, 'unity_version': '2020.3.49f1'}:
            fail('config', 'Pin the exact Unity Yarn bundle variant')

    def parse(self, raw, config):
        self.validate_config(config)
        inner_cfg = {'variant': YARN, 'unity_version': '2020.3.49f1'}
        adapter, parsed, grouped, occurrence_count = YarnTextAsset(), [], OrderedDict(), 0
        for key, body in unpack(raw):
            document = adapter.parse(body, inner_cfg)
            admitted = {unit.key: unit.source for unit in document.units}
            doc_index = len(parsed); parsed.append((key, document))
            for number, cells in rows(document.state.inner.state.text):
                if number == 1 or (len(cells) == 1 and not cells[0].value): continue
                if len(cells) != 5 or not cells[0].value: fail('bundle', 'Invalid underlying CSV row')
                ident, value = cells[0].value, cells[1].value
                row_key = f'row-{number:06d}'
                occurrence_count += 1
                if occurrence_count > MAX_OCCURRENCES or (ident not in grouped and len(grouped) >= MAX_GROUPS):
                    fail('limit', 'Yarn bundle line identity budget exceeded')
                item = grouped.setdefault(ident, {'values': set(), 'contexts': set(), 'occurrences': [], 'admitted': True})
                item['values'].add(value)
                item['contexts'].add((cells[2].value, cells[3].value, cells[4].value))
                item['occurrences'].append((doc_index, row_key))
                if admitted.get(row_key) != value or not LINE_ID.fullmatch(ident) or not plain(value):
                    item['admitted'] = False
        units, groups, protected = [], [], 0
        for ident, item in grouped.items():
            if not item['admitted'] or len(item['values']) != 1 or len(item['contexts']) != 1:
                protected += 1; continue
            value = next(iter(item['values']))
            groups.append(Group(ident, value, tuple(item['occurrences'])))
            units.append(Unit(ident, value, order=len(units)))
        diagnostics = (Diagnostic('protected_ids', 'Conflicting or unqualified line IDs remain unchanged', severity='info'),) if protected else ()
        return Document(FORMAT, raw, tuple(units), Snapshot(tuple(parsed), tuple(groups), protected), diagnostics)

    def render(self, document, translations, config):
        self.validate_config(config)
        try: changes = capture_map(translations)
        except ValueError as error: raise FormatError('mapping', 'Invalid translation mapping') from error
        if type(document) is not Document or type(document.raw) is not bytes:
            fail('snapshot', 'Invalid Yarn bundle document')
        baseline = self.parse(document.raw, config)
        if not same(document, baseline): fail('snapshot', 'Yarn bundle snapshot changed')
        known = {group.key: group for group in baseline.state.groups}
        if any(key not in known or not plain(value) for key, value in changes.items()):
            fail('controls', 'Only admitted plain line IDs may be edited')
        target_bytes = 0
        for ident, value in changes.items():
            try: target_bytes += len(value.encode('utf8', 'strict')) * len(known[ident].occurrences)
            except UnicodeError as error: raise FormatError('encoding', 'Invalid Unicode target') from error
            if target_bytes > MAX_TOTAL: fail('limit', 'Expanded Yarn replacements exceed their budget')
        updates = [dict() for _ in baseline.state.entries]
        for ident, target in changes.items():
            for doc_index, row_key in known[ident].occurrences:
                updates[doc_index][row_key] = target
        inner_cfg = {'variant': YARN, 'unity_version': '2020.3.49f1'}
        adapter = YarnTextAsset()
        result = pack(tuple((key, adapter.render(doc, updates[index], inner_cfg))
                            for index, (key, doc) in enumerate(baseline.state.entries)))
        fresh = self.parse(result, config)
        expected = [(u.key, changes.get(u.key, u.source)) for u in baseline.units]
        if [(u.key, u.source) for u in fresh.units] != expected or not same(document, baseline):
            fail('snapshot', 'Edited bundle changed its protected projection')
        return result
