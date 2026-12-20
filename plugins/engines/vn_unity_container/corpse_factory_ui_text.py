# SPDX-License-Identifier: GPL-3.0-only
"""Reviewed native uGUI/TMP initial text literals; opaque UI state preserved.

Exact source DLL metadata gives Graphic/MaskableGraphic serialized fields and
the zero-call CullStateChanged event, followed by FontData/m_Text for uGUI or
TMP_Text.m_text for TMP. Class/PPtr and known suffix extents are pinned here.
"""
from struct import unpack_from
from scriptneko.sdk import Document, Unit
from .corpse_factory import string
from .corpse_factory_literals import CorpseFactoryLiterals, Cell, Field, pieces, literal, fail

FORMAT = 'vn_unity_container:corpse-factory-ui-initial-text-literals'
VARIANT = 'corpse-factory-unity2020-ugui-tmp-initial-text-v1'
TAILS = {595: (0,), 1044: (16,), 1597: (408,), 1491: (492, 516)}


def parse(raw):
    if type(raw) is not bytes or not 88 <= len(raw) <= 262144:
        fail('limit', 'Expected a bounded native uGUI/TMP text object')
    file_id, script_id = unpack_from('<iq', raw, 16)
    if raw[12:16] not in (bytes(4), b'\1\0\0\0') or file_id != 1 or script_id not in TAILS:
        fail('variant', 'Expected an exact reviewed uGUI/TMP native script reference')
    _, at = string(raw, 28, 256)
    # MaterialPPtr,ColorRGBA,RaycastTarget,RaycastPadding,Maskable,CullEvent.
    if at + 56 > len(raw) or unpack_from('<I', raw, at + 28)[0] not in (0, 1) or unpack_from('<I', raw, at + 48)[0] not in (0, 1) or unpack_from('<I', raw, at + 52)[0] != 0:
        fail('variant', 'Unknown native Graphic fields or nonempty cull event')
    at += 56
    if script_id in (595, 1044):
        at += 56  # Exact serialized FontData: PPtr plus eleven4-byte fields.
    start = at
    value, at = string(raw, at, 262144)
    if len(raw) - at not in TAILS[script_id]:
        fail('variant', 'Unknown native uGUI/TMP text suffix extent')
    runs = pieces(value)
    units, keys = [], []
    for ordinal, (a, b) in enumerate(runs):
        if not literal(value[a:b]):
            fail('literal', 'Unknown scalar in native UI initial text')
        identity = f'initial-text-run-{ordinal:03d}'
        keys.append(identity)
        units.append(Unit(identity, value[a:b], order=ordinal))
    fields = (Field(Cell(start, at, value), runs, tuple(keys)),) if keys else ()
    return Document(FORMAT, raw, tuple(units), fields)


class CorpseFactoryUiText(CorpseFactoryLiterals):
    format_id = FORMAT
    variant = VARIANT
    _parse = staticmethod(parse)
