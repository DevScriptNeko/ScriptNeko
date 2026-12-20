# SPDX-License-Identifier: GPL-3.0-only
"""Native initial UI and end-game fields from the source-pinned If Found build."""
from collections.abc import Mapping
from dataclasses import dataclass
from struct import pack, unpack_from

from scriptneko.sdk import Document, FormatError, Unit
from .iffound_actor_facts import Fields
from .iffound_controlled import allowed, controls

FORMAT = 'vn_unity_container:iffound-fallback-ui'
VARIANT = 'unity-2019-3-iffound-loca-fallback-ui-v1'
TMP_TAILS = {'TextMeshPro':540,'TextMeshProUGUI':552}
KINDS = {'EndGameGroup','TextMesh','Text',*TMP_TAILS}


@dataclass(frozen=True)
class TextField:
    key: str
    value: str
    start: int
    stop: int


def read_field(fields, key):
    start = fields.pos
    text = fields.text()
    return TextField(key,text,start,fields.pos)


def native_fields(raw, kind):
    if type(raw) is not bytes or not 16 <= len(raw) <= 1024**2 or kind not in KINDS:
        raise ValueError('Unexpected native UI component extent or type')
    fields = Fields(raw)
    if kind == 'TextMesh':
        # Native class 102 type tree, after the object's GameObject PPtr.
        fields.pos = 12
        unit = read_field(fields,'text-mesh')
        if len(raw)-fields.pos != 48:
            raise ValueError('TextMesh suffix differs from the qualified type tree')
        return (unit,)
    if raw[12:16] not in (bytes(4),b'\x01\0\0\0'):
        raise ValueError('Unexpected MonoBehaviour enable flags')
    fields.text()
    at = fields.pos
    if kind == 'EndGameGroup':
        if len(raw)<at+8 or any(value not in (0,1) for value in unpack_from('<II',raw,at)):
            raise ValueError('Unexpected EndGameGroup initial native bool fields')
        fields.pos += 8
        placement = read_field(fields,'text-to-place')
        display = read_field(fields,'text-to-show')
        # Remaining Fungus event, pointer, and timing fields are opaque.
        fields.text()
        if len(raw)-fields.pos<100:
            raise ValueError('EndGameGroup protected suffix is incomplete')
        return placement,display
    if (len(raw)<at+40 or any(value not in (0,1) for value in unpack_from('<II',raw,at+28))
            or unpack_from('<I',raw,at+36)[0]!=0):
        raise ValueError('Unexpected Graphic/MaskableGraphic layout or cull event')
    fields.pos += 40
    if kind == 'Text':
        fields.pos += 56
        text = read_field(fields,'ugui-text')
        fields.done()
        return (text,)
    text = read_field(fields,'text-mesh-pro')
    if len(raw)-fields.pos != TMP_TAILS[kind]:
        raise ValueError('Unexpected TMP native suffix length')
    return (text,)


class IfFoundFallbackUi:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'

    @staticmethod
    def validate_config(config):
        if (not isinstance(config,Mapping) or set(config)!={'variant','component'}
                or config['variant']!=VARIANT or config['component'] not in KINDS):
            raise FormatError('config','Select a qualified If Found native UI component')

    def parse(self, raw, config):
        self.validate_config(config)
        try:
            fields = native_fields(raw,config['component'])
        except (ValueError,OverflowError) as error:
            raise FormatError('layout','Unsupported native If Found UI fields') from error
        units = tuple(Unit(s.key,s.value,order=i) for i,s in enumerate(field for field in fields if allowed(field.value)))
        return Document(FORMAT,raw,units,fields)

    def render(self, document, translations, config):
        if type(document) is not Document or not isinstance(translations,Mapping):
            raise FormatError('snapshot','Expected a parsed If Found UI snapshot')
        baseline = self.parse(document.raw,config)
        if document != baseline or document.state != baseline.state:
            raise FormatError('snapshot','If Found native UI snapshot changed')
        edits = dict(translations)
        if edits.keys()-{u.key for u in baseline.units}:
            raise FormatError('literal','Unknown native If Found UI field')
        parts, cursor = [], 0
        for field in baseline.state:
            wanted = edits.get(field.key,field.value)
            if wanted == field.value:
                continue
            if not allowed(wanted) or controls(wanted)!=controls(field.value):
                raise FormatError('literal','Preserve native If Found UI delimiters and controls')
            data = wanted.encode('utf-8')
            if len(data)>65536:
                raise FormatError('limit','Native If Found UI field exceeds 64 KiB')
            parts.extend((baseline.raw[cursor:field.start],pack('<I',len(data)),data,bytes(-len(data)%4)))
            cursor = field.stop
        if not parts:
            return baseline.raw
        parts.append(baseline.raw[cursor:])
        result = b''.join(parts)
        fresh = self.parse(result,config)
        if [(u.key,u.source) for u in fresh.units] != [(u.key,edits.get(u.key,u.source)) for u in baseline.units]:
            raise FormatError('verify','Native If Found UI field identity changed')
        return result
