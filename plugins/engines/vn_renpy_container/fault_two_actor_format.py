"""Isolated stock SDK wrapper applying exact milestone two labels."""
from dataclasses import replace
from hashlib import sha256

from .fault_one_actor_format import FaultCharacterLabels
from scriptneko.sdk import Document, FormatError

from .fault_two_actor_envelope import prefix,split
FORMAT = 'vn_renpy_container:fault-two-local-character-labels'
from .fault_two_actor_metadata import two_names


class FaultTwoLabels(FaultCharacterLabels):
    format_id=FORMAT

    def project(self,declaration,native,codec,config):
        labels=two_names(declaration,self.cancellation)
        document=codec.parse(native,config)
        return tuple(replace(u,speaker=labels.get(u.speaker,u.speaker)) for u in document.units),document

    def parse(self,raw,config):
        codec,config=self.parent(config)
        declaration,native=split(raw)
        units,document=self.project(declaration,native,codec,config)
        return Document(self.format_id,raw,units,sha256(raw).hexdigest(),document.diagnostics)

    def render(self,document,translations,config):
        if type(document) is not Document or document.format_id!=self.format_id:
            raise FormatError('snapshot','Expected original Fault Two projection')
        codec,config=self.parent(config)
        declaration,native=split(document.raw)
        units,parent=self.project(declaration,native,codec,config)
        if document!=Document(self.format_id,document.raw,units,sha256(document.raw).hexdigest(),parent.diagnostics):
            raise FormatError('snapshot','Fault Two projection differs from the original')
        return prefix(declaration)+codec.render(parent,translations,config)
