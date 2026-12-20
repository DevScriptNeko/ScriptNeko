# SPDX-License-Identifier: GPL-3.0-only
"""Fingerprint-qualified native character labels over inert editable RPYC.

Names are data supplied by an exact-source recipe, not evaluated game code.
The provenance hashes identify native declaration members in the recipe's
pinned container. Export always remains ordinary native RPYC.
"""
from collections.abc import Mapping
from collections import Counter
from dataclasses import dataclass, replace
import re
from scriptneko.sdk import Document, FormatError
from .compiled_editable import EditableCompiledRpycLiterals, capture, fields, targets

CID = 'vn_renpy_container:rpyc-character-names'


def fail(message):
    raise FormatError('snapshot', message)


def bounded_mapping(value, limit):
    if not isinstance(value, Mapping) or not 1 <= len(value) <= limit:
        raise FormatError('config', 'Character metadata requires a bounded nonempty mapping')
    size = len(value)
    result = {}
    for index, pair in enumerate(value.items()):
        if index >= limit or type(pair) not in (tuple, list) or len(pair) != 2:
            raise FormatError('config', 'Character metadata mapping changed during capture')
        key, text = pair
        if (type(key) is not str or not 1 <= len(key) <= 256 or key in result
                or type(text) is not str or not 1 <= len(text) <= 256
                or any(ord(c) < 32 for c in key + text)):
            raise FormatError('config', 'Character metadata requires exact bounded strings')
        result[key] = text
    if len(result) != size:
        raise FormatError('config', 'Character metadata mapping changed during capture')
    return result


def configuration(config):
    if not isinstance(config, Mapping):
        raise FormatError('config', 'Select a native dialect and fingerprinted character declarations')
    size = len(config)
    if size not in (3, 4):
        raise FormatError('config', 'Select a native dialect and fingerprinted character declarations')
    captured = {}
    for index, pair in enumerate(config.items()):
        if index >= size or type(pair) not in (tuple, list) or len(pair) != 2:
            raise FormatError('config', 'Character configuration changed during capture')
        key, value = pair
        if type(key) is not str or key not in ('variant', 'names', 'definitions', 'alias_links') or key in captured:
            raise FormatError('config', 'Character configuration keys are not exact')
        captured[key] = value
    if len(captured) != size or len(config) != size or not {'variant', 'names', 'definitions'} <= set(captured):
        raise FormatError('config', 'Character configuration changed during capture')
    config = captured
    variant = config['variant']
    EditableCompiledRpycLiterals().validate_config({'variant': variant})
    names = bounded_mapping(config['names'], 1024)
    definitions = bounded_mapping(config['definitions'], 32)
    if any(not key.endswith('.rpyc') or '..' in key or key.startswith(('/', '\\'))
           or re.fullmatch('[0-9a-f]{64}', value) is None for key, value in definitions.items()):
        raise FormatError('config', 'Native declaration members require exact SHA-256 provenance')
    result = variant, tuple(sorted(names.items())), tuple(sorted(definitions.items()))
    if 'alias_links' not in config:
        return result
    links = bounded_mapping(config['alias_links'], 1024)
    if set(links) & names.keys() or not set(links.values()) <= names.keys():
        raise FormatError('config', 'Alias links must point directly to authored character identifiers')
    return (*result, tuple(sorted(links.items())))


@dataclass(frozen=True, slots=True)
class Snapshot:
    parent: object
    config: tuple


def snapshot(document):
    if type(document) is not Document:
        fail('Character-labelled RPYC requires its original document')
    values = fields(document, {'format_id', 'raw', 'units', 'state', 'diagnostics', 'api_version'})
    if (type(values['format_id']) is not str or values['format_id'] != CID
            or type(values['api_version']) is not int or values['api_version'] != 1
            or type(values['state']) is not Snapshot):
        fail('Character-labelled RPYC has a foreign identity')
    state = values['state']
    frozen = state.config
    if (type(frozen) is not tuple or len(frozen) not in (3, 4) or type(frozen[0]) is not str or not 1 <= len(frozen[0]) <= 256
            or any(type(rows) is not tuple or not 1 <= len(rows) <= limit
                   or any(type(row) is not tuple or len(row) != 2
                          or any(type(v) is not str or not 1 <= len(v) <= 256 for v in row) for row in rows)
                   for rows, limit in zip(frozen[1:], (1024, 32, 1024)))):
        fail('Character-labelled RPYC private metadata changed')
    native = Document(EditableCompiledRpycLiterals.format_id, values['raw'], values['units'], state.parent, values['diagnostics'])
    return capture(native), frozen


class CharacterNamedRpyc:
    api_version = 1
    format_id = CID
    version = '1.0.0'

    def __init__(self):
        self.parent = EditableCompiledRpycLiterals()

    def validate_config(self, config):
        configuration(config)

    def parse(self, raw, config):
        frozen = configuration(config)
        parent = self.parent.parse(raw, {'variant': frozen[0]})
        return self._project(parent, frozen)

    def _project(self, parent, frozen):
        names = dict(frozen[1])
        repeated = Counter(names.values())
        labels = {alias: (name + ' [' + alias + ']' if repeated[name] > 1 else name)
                  for alias, name in names.items()}
        if len(frozen) == 4:
            labels.update({alias: labels[target] for alias, target in frozen[3]})
        units = tuple(replace(u, speaker=labels.get(u.speaker, u.speaker)) for u in parent.units)
        result = Document(CID, parent.raw, units, Snapshot(parent.state, frozen), parent.diagnostics)
        snapshot(result)
        return result

    def render(self, document, translations, config):
        baseline = snapshot(document)
        frozen = configuration(config)
        if frozen != baseline[1]:
            fail('Character-labelled RPYC metadata changed')
        native = self.parent.parse(baseline[0][2], {'variant': frozen[0]})
        checked = self._project(native, frozen)
        if snapshot(checked) != baseline:
            fail('Character-labelled RPYC document or metadata changed')
        admitted = targets(translations, {u.key for u in checked.units})
        from .amrilato_english_markers import validate
        validate(frozen, checked.raw, checked.units, admitted)
        if snapshot(document) != baseline:
            fail('Character-labelled RPYC changed during target capture')
        output = self.parent.render(native, admitted, {'variant': frozen[0]})
        if snapshot(document) != baseline:
            fail('Character-labelled RPYC changed during native rendering')
        return output
