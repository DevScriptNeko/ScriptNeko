# SPDX-License-Identifier: GPL-3.0-only
"""Extend the exact NORCO resources.assets bundle without separate file ownership."""
from dataclasses import dataclass
from hashlib import sha256

from scriptneko.sdk import Document, FormatError, GameAssetError, Unit
from .norco_locale_fields import NorcoLocaleFields, NorcoLocalePackage
from .simple_textasset import decode
from .snapshot import same
from .yarn_bundle import pack, unpack
from .norco_resource_labels import editable_occurrences, labels, replace_values


FORMAT = 'vn_unity_container:norco-yarn-and-resource-labels'
PACKAGE = 'vn_unity_container:norco-native-english-resources'
ASSET = 'norco_Data/resources.assets'
RESOURCE_IDS = (
    142, 143, 151, 166, 176, 177, 188, 190, 191, 205, 206, 217, 226, 233, 235, 244, 253, 260,
    277, 282, 295, 301, 307, 308, 313, 315, 317, 324, 344, 354, 361, 364, 368, 386, 412,
)
YARN_IDS = (
    106, 115, 144, 150, 238, 241, 270, 281, 325, 330, 346, 447, 448, 449, 450, 451, 452, 453,
    454, 455, 456, 457, 458,
)
RESOURCE_OBJECTS = frozenset(f'object-{path - 1:06d}' for path in RESOURCE_IDS)
EXPECTED = tuple(f'class-49/path-p{path}.textasset' for path in YARN_IDS + RESOURCE_IDS)


@dataclass(frozen=True)
class State:
    yarn: Document
    links: tuple


def label_key(native, key):
    return 'ui-' + sha256(f'{native}\0{key}'.encode('utf-8')).hexdigest()


class NorcoResourceBundle(NorcoLocaleFields):
    format_id = FORMAT

    def parse(self, raw, config):
        entries = unpack(raw)
        resources = {key: body for key, body in entries if key in RESOURCE_OBJECTS}
        if resources.keys() != RESOURCE_OBJECTS:
            raise FormatError('bundle', 'Select the 35 exact en-US ResourceManager TextAssets')
        yarn = NorcoLocaleFields().parse(pack(tuple(
            (key, body) for key, body in entries if key not in resources
        )), config)
        units = list(yarn.units)
        admitted, _ = editable_occurrences(resources)
        links = []
        for native, body in resources.items():
            for row in labels(decode(body).text):
                if row.key not in admitted[native]:
                    continue
                ident = label_key(native, row.key)
                links.append((ident, native, row.key))
                units.append(Unit(ident, row.value.strip(), order=len(units)))
        return Document(FORMAT, raw, tuple(units), State(yarn, tuple(links)), yarn.diagnostics)

    def render(self, document, translations, config):
        self.validate_config(config)
        baseline = self.parse(document.raw, config)
        if not same(baseline, document):
            raise FormatError('snapshot', 'NORCO bundle changed while editing')
        if set(translations) - {unit.key for unit in baseline.units}:
            raise FormatError('unknown_unit', 'Edit only the exact qualified English Yarn or Resource label')
        if not translations:
            return baseline.raw
        yarn = baseline.state.yarn
        yarn_changes = {unit.key: translations[unit.key] for unit in yarn.units if unit.key in translations}
        yarn_native = dict(unpack(NorcoLocaleFields().render(yarn, yarn_changes, config)))
        entries = unpack(baseline.raw)
        resource_native = {key: body for key, body in entries if key in RESOURCE_OBJECTS}
        admitted, _ = editable_occurrences(resource_native)
        updates = {}
        for ident, native, key in baseline.state.links:
            if ident in translations:
                updates.setdefault(native, {})[key] = translations[ident]
        revised = pack(tuple(
            (key, replace_values(body, updates[key], admitted[key]) if key in updates else yarn_native.get(key, body))
            for key, body in entries
        ))
        check = self.parse(revised, config)
        if baseline.state.links != check.state.links or [
            (unit.key, translations.get(unit.key, unit.source), unit.speaker) for unit in baseline.units
        ] != [(unit.key, unit.source, unit.speaker) for unit in check.units]:
            raise FormatError('snapshot', 'NORCO rebuild changed exact unit or role bindings')
        return revised


class NorcoResourcePackage(NorcoLocalePackage):
    codec_id = PACKAGE

    def __init__(self, cancellation=None):
        super().__init__(cancellation)
        self.format = NorcoResourceBundle()

    def validate_config(self, config):
        super().validate_config(config)
        if config['asset_file'] != ASSET or tuple(config['text_members']) != EXPECTED:
            raise GameAssetError('config', 'Select the exact NORCO English Resources profile and serialized carrier')
