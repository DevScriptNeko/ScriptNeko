# SPDX-License-Identifier: GPL-3.0-only
"""Four exact authored speaker labels in the plain Steam Tokyo Babel script."""

from collections.abc import Mapping
from dataclasses import replace
from hashlib import sha256
import re

from scriptneko.sdk import Document

from .msc import bounded_text, fail
from .publisher_cast import CONFIG, TokyoBabelMscPublisherCast


ID = 'vn_propeller_plain:msc-inline-authored-label'
VARIANT = 'tokyo-babel-en-four-exact-inline-authored-labels'
NATIVE = TokyoBabelMscPublisherCast()
PREFIX = re.compile(r'^\s*-([A-Za-z][A-Za-z .’\'\-]{0,35})-"')
WITNESSES = {
    'tbco001.msc': ('msc-000310', 'Voice DSET', 'Setsuna',
                  '381a2c3649712b8d1ac5e86ee1cd44b8ad7e89e8e37400f889ea17bee4ea5c9b'),
    'tbrg002.msc': ('msc-003109', 'Voice TWG', 'The Two',
                  'c58e44b4e65d7794747bc4a938bc585f40cce8fb9c885694d7952af9c58eacce'),
    'tbzy006b.msc': ('msc-001185', 'Voice DLIL', 'Lilith',
                   '8b6dc7d13207f32a2b4a4b5a8cad042000eb17874841b736ede6ae8004618577'),
    'tbzy007_b.msc': ('msc-000208', None, 'Sorami',
                    '39acfb3a2ca786f288fa6252d660fec7e3ae2e9e56e5002a2326f4547ccc8fec'),
}


class TokyoBabelInlineAuthoredLabel:
    api_version = 1
    version = '1.0.0'
    format_id = ID

    @staticmethod
    def validate_config(config):
        if (not isinstance(config, Mapping) or config.keys() != {'variant', 'member'}
                or config['variant'] != VARIANT or type(config['member']) is not str
                or config['member'] not in WITNESSES):
            fail('config', 'Select one of the four reviewed Tokyo Babel inline speaker units')

    def _snapshot(self, raw, config):
        self.validate_config(config)
        key, voice, label, expected = WITNESSES[config['member']]
        native = NATIVE.parse(raw, CONFIG)
        unit = next((unit for unit in native.units if unit.key == key), None)
        marker = PREFIX.match(unit.source) if unit is not None else None
        if marker is None or marker[1] != label or unit.speaker != voice:
            fail('edition', 'The local inline name or original native voice link differs')
        normalized = NATIVE.render(native, {key: marker[0] + 'Q'}, CONFIG)
        if sha256(normalized).hexdigest() != expected:
            fail('edition', 'MSC bytes outside the qualified dialogue text differ')
        return native, replace(unit, source=unit.source[marker.end()-1:], speaker=label, order=0), marker[0][:-1]

    def parse(self, raw, config):
        native, editable, prefix = self._snapshot(raw, config)
        return Document(self.format_id, raw, (editable,), (native.state, prefix))

    def render(self, document, replacements, config):
        if type(document) is not Document or not isinstance(replacements, Mapping):
            fail('contract', 'Inline MSC export requires one captured document and a target mapping')
        native, editable, prefix = self._snapshot(document.raw, config)
        expected = Document(self.format_id, document.raw, (editable,), (native.state, prefix))
        if document != expected or document.state != expected.state:
            fail('snapshot', 'The captured MSC document differs from the native inline label')
        if replacements.keys() - {editable.key}:
            fail('key', 'Only the reviewed inline-label dialogue is writable in this scenario')
        new = replacements.get(editable.key, editable.source)
        if type(new) is not str or not new.startswith('"') or not bounded_text(new[1:]):
            fail('literal', 'Keep the opening quote and write an ordinary dialogue line')
        result = NATIVE.render(native, {editable.key: prefix + new}, CONFIG)
        fresh = self.parse(result, config)
        if fresh.units != (replace(editable, source=new),):
            fail('verify', 'The edited inline speaker dialogue differs after reopening')
        return result
