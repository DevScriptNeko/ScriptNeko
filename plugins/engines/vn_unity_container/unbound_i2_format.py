# SPDX-License-Identifier: GPL-3.0-only
"""Restricted English I2 object format, staging only."""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256

from scriptneko.sdk import Document, FormatError, Unit
from .unbound_i2_policy import Invalid, parse, plain, render

ID = 'vn_unity_container:unbound-i2-en'
VARIANT = 'unbound-i2-en-2020-3-v1'
MAX_UNITS = 100_000


def fail(code, message):
    raise FormatError(code, message)


@dataclass(frozen=True, slots=True)
class Snapshot:
    digest: bytes
    source: object


class UnboundI2:
    api_version = 1
    format_id = ID
    version = '1.0.0'

    @staticmethod
    def validate_config(config):
        if type(config) is not dict or config != {'variant': VARIANT}:
            fail('config', 'Select the exact I2 English format')

    def parse(self, raw, config):
        self.validate_config(config)
        try: source = parse(raw)
        except (ValueError, TypeError, OverflowError) as error:
            raise FormatError('format', 'Invalid English I2 object') from error
        units = tuple(Unit(term.key, term.text, speaker=term.speaker, order=i)
                      for i, term in enumerate(t for t in source.terms if t.editable))
        self.validate_config(config)
        return Document(ID, raw, units, Snapshot(sha256(raw).digest(), source))

    def render(self, document, translations, config):
        self.validate_config(config)
        if type(document) is not Document or type(document.raw) is not bytes:
            fail('snapshot', 'Expected an I2 snapshot')
        current = self.parse(document.raw, config)
        if (document.format_id != ID or document.api_version != 1 or type(document.state) is not Snapshot
                or document.state != current.state or document.units != current.units
                or document.diagnostics != current.diagnostics):
            fail('snapshot', 'I2 snapshot changed')
        if not isinstance(translations, Mapping) or len(translations) > MAX_UNITS:
            fail('contract', 'Expected a bounded translation mapping')
        allowed = {unit.key for unit in current.units}
        captured = {}
        try:
            for key in translations:
                if type(key) is not str or key not in allowed or key in captured:
                    fail('unknown_key', 'Unknown or duplicated I2 term')
                value = translations[key]
                if not plain(value): fail('unsafe_text', 'Text contains unsupported control syntax')
                captured[key] = value
            if len(captured) != len(translations): fail('contract', 'Translation mapping changed')
        except (KeyError, RuntimeError, TypeError) as error:
            raise FormatError('contract', 'Translation mapping changed') from error
        fresh = self.parse(document.raw, config)
        if (document.state != fresh.state or document.units != fresh.units
                or document.diagnostics != fresh.diagnostics or document.format_id != ID):
            fail('snapshot', 'I2 source changed during capture')
        try: output = render(current.state.source, captured)
        except (Invalid, OverflowError) as error:
            raise FormatError('format', 'Unsupported I2 edit') from error
        self.validate_config(config)
        return output
