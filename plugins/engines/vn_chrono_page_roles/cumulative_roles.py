# SPDX-License-Identifier: GPL-3.0-only
"""Bind qualified Chrono source speaker links to the existing KAG text slots."""

from collections.abc import Mapping
from dataclasses import replace
from hashlib import sha256

from scriptneko.sdk import Document, FormatError

from . import native as legacy
from .witnesses import WITNESSES


FORMAT = 'vn_chrono_page_roles:cumulative'


def fail(code):
    raise FormatError(code,'The Chrono speaker witness does not match the admitted KAG structure')


def backends():
    return {entry.format_id.replace('chrono_page_names:','vn_chrono_page_roles:',1):entry
            for adapter in legacy.UPGRADE.values() for entry in (adapter.__bases__[1],adapter)}


def shape(document):
    state=document.state
    if isinstance(state,tuple):
        _,encoding,bom,text,fields,body=state
        spans=[(key,slot.start,slot.end) for key,slot in fields]
        if body is not None:
            spans.extend((key,start,end) for key,start,end,_ in body.state.spans)
    else:
        encoding,bom,text=state.encoding,state.bom,state.text
        spans=[(key,start,end) for key,start,end,_ in state.spans]
    digest=sha256()
    digest.update(encoding.encode()+b'\x00'+bom)
    position=0
    for key,start,end in sorted(spans,key=lambda row:row[1:]):
        if not position<=start<end<=len(text):
            fail('chrono_role_span_overlap')
        gap=text[position:start].encode(encoding)
        digest.update(len(gap).to_bytes(8,'little'))
        digest.update(gap)
        digest.update(key.encode()+b'\x00')
        position=end
    digest.update(text[position:].encode(encoding))
    return digest.hexdigest()


class CumulativePageRoles:
    api_version=1
    format_id=FORMAT
    version='1.0.0'

    def __init__(self,witnesses=None):
        self.witnesses=WITNESSES if witnesses is None else witnesses

    def _backend(self,config):
        if not isinstance(config,Mapping) or set(config)!={'witness'} or type(config['witness']) is not str:
            fail('chrono_role_binding')
        row=self.witnesses.get(config['witness'])
        if row is None:
            fail('chrono_role_binding')
        return backends()[row['codec_id']](),row['config'],row

    def validate_config(self,config):
        adapter,options,_=self._backend(config)
        adapter.validate_config(options)

    def parse(self,raw,config):
        adapter,options,witness=self._backend(config)
        base=adapter.parse(raw,options)
        if shape(base)!=witness['shape']:
            fail('chrono_role_control_shape')
        roles=witness['roles']
        baseline={unit.key:unit.speaker for unit in base.units}
        if not roles.keys()<=baseline.keys() or any(baseline[key] is not None for key in roles):
            fail('chrono_role_assignment_conflict')
        units=tuple(replace(unit,speaker=roles[unit.key]) if unit.key in roles else unit for unit in base.units)
        return replace(base,format_id=FORMAT,units=units)

    def render(self,document,translations,config):
        if type(document) is not Document or not isinstance(translations,Mapping):
            fail('chrono_role_snapshot')
        checked=self.parse(document.raw,config)
        if document!=checked or document.state!=checked.state:
            fail('chrono_role_snapshot')
        adapter,options,_=self._backend(config)
        original=adapter.parse(document.raw,options)
        targets=dict(translations)
        output=adapter.render(original,targets,options)
        target=self.parse(output,config)
        if target.units!=tuple(replace(unit,source=targets[unit.key]) if unit.key in targets else unit
                               for unit in checked.units):
            fail('chrono_role_edit_shape')
        return output
