# SPDX-License-Identifier: GPL-3.0-only
"""Import only proven editable RPYC literals; retain every other native byte."""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256

from scriptneko.sdk import Cancellation, Diagnostic, Document, FormatError, Unit
from .compiled import CompiledRpycLiterals, MAX_BYTES, MAX_LITERAL, MAX_UNITS
from .compiled_graph import MAX_NODES


def fail(code, message):
    raise FormatError(code, message)


def configuration(value):
    try:
        if not isinstance(value, Mapping) or len(value) != 1:
            fail('config', 'RPYC editable format requires one explicit dialect')
        result = {}
        for ordinal, pair in enumerate(value.items()):
            if ordinal != 0 or type(pair) not in (tuple, list) or len(pair) != 2:
                fail('config', 'RPYC editable configuration changed during capture')
            key, variant = pair
            if type(key) is not str or key != 'variant' or type(variant) is not str or not 1 <= len(variant) <= 256:
                fail('config', 'RPYC editable format requires an exact dialect string')
            result[key] = variant
        if len(result) != 1:
            fail('config', 'RPYC editable configuration changed during capture')
        return result
    except (AttributeError, OSError, TypeError, ValueError, OverflowError) as error:
        if isinstance(error, FormatError):
            raise
        raise FormatError('config', 'RPYC editable configuration cannot be captured') from error


@dataclass(frozen=True, slots=True)
class Snapshot:
    digest: str
    variant: str
    editable_keys: tuple
    parent_units: int
    opaque_units: int


def fields(value, expected):
    """Require present exact instance fields, including dataclass defaults."""
    namespace = object.__getattribute__(value, '__dict__')
    if (type(namespace) is not dict or len(namespace) != len(expected)
            or any(type(key) is not str for key in namespace)
            or set(namespace) != expected):
        fail('snapshot', 'RPYC editable snapshot instance fields changed')
    return namespace.copy()


def capture(document):
    """Capture only bounded builtin fields; never compare caller-defined values."""
    try:
        if type(document) is not Document:
            fail('snapshot', 'RPYC editable format requires its exact original document')
        doc = fields(document, {'format_id', 'raw', 'units', 'state', 'diagnostics', 'api_version'})
        if (type(doc['format_id']) is not str or doc['format_id'] != EditableCompiledRpycLiterals.format_id
                or type(doc['api_version']) is not int or doc['api_version'] != 1
                or type(doc['raw']) is not bytes or len(doc['raw']) > MAX_BYTES
                or type(doc['units']) is not tuple or len(doc['units']) > MAX_UNITS
                or type(doc['diagnostics']) is not tuple or len(doc['diagnostics']) > MAX_NODES
                or type(doc['state']) is not Snapshot):
            fail('snapshot', 'RPYC editable format requires its exact original document')
        state = doc['state']
        if (type(state.digest) is not str or len(state.digest) != 64
                or type(state.variant) is not str or not 1 <= len(state.variant) <= 256
                or type(state.editable_keys) is not tuple or len(state.editable_keys) > MAX_UNITS
                or any(type(key) is not str or not 1 <= len(key) <= 256 for key in state.editable_keys)
                or type(state.parent_units) is not int or not 0 <= state.parent_units <= MAX_UNITS
                or type(state.opaque_units) is not int or not 0 <= state.opaque_units <= state.parent_units):
            fail('snapshot', 'RPYC editable private snapshot fields changed')
        units, diagnostics, characters = [], [], 0
        for unit in doc['units']:
            if type(unit) is not Unit:
                fail('snapshot', 'RPYC editable unit fields changed')
            values = fields(unit, {'key', 'source', 'target', 'speaker', 'gender', 'order'})
            if (type(values['key']) is not str or not 1 <= len(values['key']) <= 256
                    or type(values['source']) is not str or len(values['source']) > MAX_LITERAL
                    or values['target'] is not None or type(values['gender']) is not str or len(values['gender']) > 32
                    or type(values['order']) is not int or not 0 <= values['order'] < MAX_NODES
                    or values['speaker'] is not None and (type(values['speaker']) is not str or len(values['speaker']) > MAX_LITERAL)):
                fail('snapshot', 'RPYC editable unit fields changed')
            characters += len(values['source']) + len(values['speaker'] or '')
            if characters > MAX_BYTES:
                fail('limit', 'RPYC editable projection exceeds its aggregate character budget')
            units.append(tuple(values[name] for name in ('key', 'source', 'target', 'speaker', 'gender', 'order')))
        for row in doc['diagnostics']:
            if type(row) is not Diagnostic:
                fail('snapshot', 'RPYC editable diagnostic fields changed')
            values = fields(row, {'code', 'message', 'location', 'severity'})
            values = tuple(values[name] for name in ('code', 'message', 'location', 'severity'))
            if any(type(value) is not str or len(value) > MAX_LITERAL for value in values):
                fail('snapshot', 'RPYC editable diagnostic fields changed')
            characters += sum(map(len, values))
            if characters > MAX_BYTES:
                fail('limit', 'RPYC editable snapshot exceeds its aggregate character budget')
            diagnostics.append(values)
        return (doc['format_id'], doc['api_version'], doc['raw'], tuple(units),
            (state.digest, state.variant, state.editable_keys, state.parent_units, state.opaque_units), tuple(diagnostics))
    except (AttributeError, KeyError) as error:
        raise FormatError('snapshot', 'RPYC editable snapshot fields are missing') from error


def unchanged(document, baseline):
    if capture(document) != baseline:
        fail('snapshot', 'RPYC editable caller snapshot changed during validation')


def targets(value, known):
    try:
        if not isinstance(value, Mapping):
            fail('text', 'RPYC editable targets require a bounded mapping')
        declared = len(value)
        if not 0 <= declared <= MAX_UNITS:
            fail('limit', 'RPYC editable targets exceed the unit budget')
        result, characters = {}, 0
        for ordinal, pair in enumerate(value.items()):
            if ordinal >= MAX_UNITS or type(pair) not in (tuple, list) or len(pair) != 2:
                fail('text', 'RPYC editable target mapping changed during capture')
            key, text = pair
            if type(key) is not str or key not in known or key in result:
                fail('unknown_key', 'RPYC editable targets require an exposed editable key')
            if type(text) is not str or len(text) > MAX_LITERAL:
                fail('text', 'RPYC editable targets require bounded exact Unicode strings')
            characters += len(text)
            if characters > MAX_BYTES:
                fail('limit', 'RPYC editable targets exceed the aggregate character budget')
            result[key] = text
        if len(result) != declared:
            fail('text', 'RPYC editable target mapping changed during capture')
        return result
    except (AttributeError, OSError, TypeError, ValueError, OverflowError) as error:
        if isinstance(error, FormatError):
            raise
        raise FormatError('text', 'RPYC editable targets cannot be captured') from error


def project(parent, config):
    if len(parent.units) != len(parent.state.spans):
        fail('contract', 'RPYC parent units and spans disagree')
    units = tuple(unit for unit, span in zip(parent.units, parent.state.spans, strict=True) if span.editable)
    state = Snapshot(sha256(parent.raw).hexdigest(), config['variant'],
        tuple(unit.key for unit in units), len(parent.units), len(parent.units) - len(units))
    result = Document(EditableCompiledRpycLiterals.format_id, parent.raw, units, state, parent.diagnostics)
    capture(result)
    return result


class EditableCompiledRpycLiterals:
    api_version = 1
    format_id = 'vn_renpy_container:rpyc-editable'
    version = '1.0.0'

    def __init__(self, cancellation=None):
        self.cancellation = cancellation if cancellation is not None else Cancellation()
        self._parent = CompiledRpycLiterals(self.cancellation)

    def validate_config(self, config):
        self._parent.validate_config(configuration(config))

    def parse(self, raw, config):
        frozen = configuration(config)
        parent = self._parent.parse(raw, frozen)
        self.cancellation.check()
        return project(parent, frozen)

    def render(self, document, translations, config):
        baseline = capture(document)
        frozen = configuration(config)
        unchanged(document, baseline)
        parent = self._parent.parse(baseline[2], frozen)
        checked = project(parent, frozen)
        unchanged(document, baseline)
        if capture(checked) != baseline:
            fail('snapshot', 'RPYC editable document differs from its fresh parent projection')
        admitted = targets(translations, set(checked.state.editable_keys))
        unchanged(document, baseline)
        # Builtin copies, freshly parsed parent state and admitted keys are the
        # only authority passed to the unchanged full canonical writer.
        output = self._parent.render(parent, admitted, frozen)
        unchanged(document, baseline)
        self.cancellation.check()
        unchanged(document, baseline)
        return output
