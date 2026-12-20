"""Exact staged Fault Two projection preserving the existing actor format."""
from collections.abc import Mapping

from .fault_one_actor_ui import CombinedFaultUI
from scriptneko.sdk import Document, FormatError

from .fault_two_actor_envelope import prefix,split
from .fault_two_actor_format import FaultTwoLabels
from .compiled import CANDIDATE_RPC2_VARIANT as DIALECT


FORMAT='vn_renpy_container:fault-two-local-actor-ui'


class FaultTwoUI(CombinedFaultUI):
    format_id=FORMAT

    def parts(self,raw,config):
        self.validate_config(config)
        if not config['actor_envelope']:
            return super().parts(raw,config)
        metadata,native=split(raw)
        base=FaultTwoLabels(self.cancel).parse(raw,{'variant':DIALECT})
        _,ui,_,codec=super().parts(native,dict(config)|{'actor_envelope':False})
        return base,ui,prefix(metadata),codec

    def parse(self,raw,config):
        current=super().parse(raw,config)
        return Document(self.format_id,current.raw,current.units,current.state,current.diagnostics)

    def render(self,document,translations,config):
        if type(document) is not Document or document.format_id!=self.format_id or not isinstance(translations,Mapping):
            raise FormatError('snapshot','Expected an original Fault Two UI document')
        if document!=self.parse(document.raw,config) or len(translations)>len(document.units):
            raise FormatError('snapshot','Expected an unchanged Fault Two UI document')
        _,ui,envelope,codec=self.parts(document.raw,config)
        edits={}
        for key,value in translations.items():
            if len(edits)>=len(document.units) or type(key) is not str or type(value) is not str or key in edits:
                raise FormatError('mapping','Expected unique bounded Fault Two translations')
            edits[key]=value
        if len(edits)!=len(translations) or set(edits)-{unit.key for unit in document.units}:
            raise FormatError('mapping','Fault Two edit plan differs from its document')
        additions={unit.key:edits.pop(unit.key) for unit in ui.units if unit.key in edits}
        native=codec.render(ui,additions,self.ui_config(config))
        if edits:
            actor=FaultTwoLabels(self.cancel); opt={'variant':DIALECT}
            native=split(actor.render(actor.parse(envelope+native,opt),edits,opt))[1]
        return envelope+native
