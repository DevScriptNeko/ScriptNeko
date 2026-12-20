# SPDX-License-Identifier: GPL-3.0-only
"""One reviewed text-mode SelectEx array in the Windows release."""
from hashlib import sha256
from struct import pack_into
from collections.abc import Mapping

from scriptneko.sdk import Document, Unit

from . import dsc
from .archive import _canonical_equal
from .scenario import BgiScenario, fail
from .making_native_pairs import _safe

VARIANT = 'making-selecth-english-1032'
CONFIG = {'variant': VARIANT}
CONTROL = '945ebb5b376f9a2b484969452e11cbed4849b4f1f23f9038e410a4fa69df492c'
FIELDS = ((956, 'choice-01'), (1000, 'choice-02'), (1016, 'choice-heading'))


class MakingSelectHeading:
    api_version, version = 1, '1.0.0'
    format_id = 'vn_bgi:scenario1-making-selecth'

    def __init__(self, cancellation=None):
        self.cancellation = cancellation

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            fail('config', 'Select the reviewed Making*Lovers choice heading')

    def parse(self, raw, config):
        self.validate_config(config)
        if type(raw) is not bytes or len(raw) > 1024**2:
            fail('limit', 'Unexpected selector envelope')
        data = dsc.decode(raw, self.cancellation)
        base, end, ops, strings, targets = BgiScenario(self.cancellation).layout(data.data, allow_opaque_strings=True)
        if base != 80 or end != 1448 or any(912 <= t <= 1052 for t in targets):
            fail('structure', 'Unexpected selector graph')
        view = bytearray(data.data[:base + end])
        code = {off: (op, args) for off, op, args in ops}
        for offset, _ in FIELDS:
            pack_into('<I', view, base + offset + 4, 0)
        if sha256(view).hexdigest() != CONTROL or strings[code[1024][1][0]][0] != b'_SelectEx':
            fail('structure', 'Only the reviewed selector is supported')
        units = []
        for offset, key in FIELDS:
            body, text = strings[code[offset][1][0]]
            if not text or len(body) > 512 or _safe(text) != body:
                fail('text', 'Invalid choice content')
            units.append(Unit(key, text, order=len(units)))
        return Document(self.format_id, raw, tuple(units), tuple(FIELDS))

    def render(self, document, translations, config):
        if type(document) is not Document or not isinstance(translations, Mapping):
            fail('snapshot', 'Supply a native choice document')
        parsed = self.parse(document.raw, config)
        if not _canonical_equal(document, parsed):
            fail('snapshot', 'Native selector changed')
        targets = {u.key: u.source for u in parsed.units}
        seen = set()
        for key, text in translations.items():
            if type(key) is not str or key not in targets or key in seen:
                fail('unknown_key', 'Absent or duplicate selector key')
            seen.add(key)
            if len(_safe(text)) > 512:
                fail('limit', 'Choice is too long')
            targets[key] = text
        if not _canonical_equal(document, parsed):
            fail('snapshot', 'Native selector changed during callbacks')
        envelope = dsc.decode(parsed.raw, self.cancellation)
        script = bytearray(envelope.data)
        for (off, key), u in zip(FIELDS, parsed.units, strict=True):
            if targets[key] != u.source:
                pack_into('<I', script, 80 + off + 4, len(script) - 80)
                script.extend(_safe(targets[key]) + b'\0')
        rebuilt = dsc.encode(envelope, bytes(script), self.cancellation)
        if {u.key: u.source for u in self.parse(rebuilt, config).units} != targets:
            fail('structure', 'Choice fields failed to round-trip')
        return rebuilt

