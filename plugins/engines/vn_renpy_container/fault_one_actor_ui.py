# SPDX-License-Identifier: GPL-3.0-only
"""Only exact fault UI literals, keeping existing actor and text unit identity."""
from collections.abc import Mapping
from dataclasses import replace
import ast

from .fatal_twelve_actor_format import prefix, split
from scriptneko.sdk import Cancellation, Document, FormatError

from .fault_one_actor_format import FaultCharacterLabels
from .compiled import CANDIDATE_RPC2_VARIANT as DIALECT
from . import compiled_ui as UI


FORMAT='vn_renpy_container:fault-one-local-actor-ui'


class CombinedFaultUI:
    api_version=1
    version='1.0.0'
    format_id=FORMAT
    can_write=True

    def __init__(self,cancellation=None):
        self.cancel=cancellation if cancellation is not None else Cancellation()

    def validate_config(self,config):
        if (not isinstance(config,Mapping) or set(config)!={'actor_envelope','omit_for_ui'}
                or type(config['actor_envelope']) is not bool or type(config['omit_for_ui']) not in (list,tuple)):
            raise FormatError('config','Expected an exact local fault UI projection')
        UI.CompiledDisplayText(self.cancel).validate_config(self.ui_config(config))

    def ui_config(self,config):
        return {'variant':DIALECT,'projection':'all','exclude_keys':config['omit_for_ui']}

    def parts(self,raw,config):
        self.validate_config(config)
        base_cfg={'variant':DIALECT}
        if config['actor_envelope']:
            metadata,native=split(raw)
            actors=FaultCharacterLabels(self.cancel)
            base=actors.parse(raw,base_cfg)
            envelope=prefix(metadata)
        else:
            base=None
            envelope=b''
            native=raw
        codec=UI.CompiledDisplayText(self.cancel)
        interface=codec.parse(native,self.ui_config(config))
        direct={span.key for span in interface.state.spans if span.role=='display'
                and type(ast.parse(span.program,mode='eval').body) is ast.Constant}
        if not interface.units or any(unit.key not in direct for unit in interface.units):
            raise FormatError('config','Only direct local fault interface literals are supported')
        return base,interface,envelope,codec

    def parse(self,raw,config):
        base,interface,_,_=self.parts(raw,config)
        current=base.units if base is not None else ()
        added=tuple(replace(unit,order=len(current)+i) for i,unit in enumerate(interface.units))
        return Document(FORMAT,raw,current+added,None,(base or interface).diagnostics)

    def render(self,document,translations,config):
        if type(document) is not Document or document.format_id!=FORMAT or not isinstance(translations,Mapping):
            raise FormatError('snapshot','Expected the original exact fault UI document')
        base,interface,envelope,codec=self.parts(document.raw,config)
        if document!=self.parse(document.raw,config) or len(translations)>len(document.units):
            raise FormatError('snapshot','Expected the original exact fault UI document')
        edits={}
        for key,value in translations.items():
            if len(edits)>=len(document.units) or type(key) is not str or type(value) is not str or key in edits:
                raise FormatError('mapping','Expected bounded unique fault UI translations')
            edits[key]=value
        if len(edits)!=len(translations):
            raise FormatError('mapping','Fault UI translations changed during capture')
        if set(edits)-{unit.key for unit in document.units}:
            raise FormatError('unknown_key','Unknown local fault interface field')
        ui_edits={unit.key:edits.pop(unit.key) for unit in interface.units if unit.key in edits}
        raw=codec.render(interface,ui_edits,self.ui_config(config))
        if edits:
            actors=FaultCharacterLabels(self.cancel)
            original=actors.parse(envelope+raw,{'variant':DIALECT})
            raw=split(actors.render(original,edits,{'variant':DIALECT}))[1]
        return envelope+raw

    def with_cancellation(self,cancellation):
        if callable(getattr(cancellation,'check',None)):
            return type(self)(cancellation)
        if callable(cancellation):
            return type(self)(Cancellation(cancellation))
        raise FormatError('contract','Cancellation must be a checker or predicate')

    def parse_with_cancellation(self,raw,config,cancellation):
        return self.with_cancellation(cancellation).parse(raw,config)

    def render_with_cancellation(self,document,translations,config,cancellation):
        return self.with_cancellation(cancellation).render(document,translations,config)
