# SPDX-License-Identifier: GPL-3.0-only
"""Reviewed native ManagedTextProvider.defaultValue literal runs.

Category/key, object/script references and complete OnValueChanged event bytes
are preserved. English default labels are not runtime-executed or fabricated.
"""
from struct import unpack_from
from scriptneko.sdk import Document, Unit
from .corpse_factory import string
from .corpse_factory_literals import CorpseFactoryLiterals, Cell, Field, pieces, literal, fail

VARIANT = 'corpse-factory-managed-text-provider-default-ui-v1'
FORMAT = 'vn_unity_container:corpse-factory-default-ui-literals'


def parse(raw):
    if type(raw) is not bytes or not 64 <= len(raw) <= 262144:
        fail('limit', 'Expected a bounded native managed UI object')
    if raw[12:16] not in (bytes(4), b'\1\0\0\0') or unpack_from('<iq', raw, 16) != (1, 144):
        fail('variant', 'Expected the reviewed ManagedTextProvider script reference')
    _, at = string(raw, 28, 256)
    category, at = string(raw, at, 256)
    key, at = string(raw, at, 256)
    if category != 'DefaultUI' or not key or len(key) > 128:
        fail('variant', 'Select the reviewed native DefaultUI labels')
    start = at
    value, at = string(raw, at, 262144)
    if len(raw) - at not in (104, 140):
        fail('variant', 'Unknown native managed text event extent')
    runs = pieces(value)
    units, keys = [], []
    for ordinal, (a, b) in enumerate(runs):
        if not literal(value[a:b]):
            fail('literal', 'Unknown control scalar in native UI label')
        identity = f'default-ui-run-{ordinal:03d}'
        keys.append(identity)
        units.append(Unit(identity, value[a:b], order=ordinal))
    fields = (Field(Cell(start, at, value), runs, tuple(keys)),) if keys else ()
    return Document(FORMAT, raw, tuple(units), fields)


class CorpseFactoryUi(CorpseFactoryLiterals):
    format_id = FORMAT
    variant = VARIANT
    _parse = staticmethod(parse)
