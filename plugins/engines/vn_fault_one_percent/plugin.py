# SPDX-License-Identifier: GPL-3.0-only
"""Local-only percent projection over the ordinary pinned Ren'Py SDK format."""

from collections.abc import Mapping
from dataclasses import replace
from hashlib import sha256
from pickletools import genops
from struct import pack,unpack_from
import unicodedata
import zlib

from scriptneko.sdk import Document, FormatError

from .monologue import FaultOneMonologue
from .quoted_speakers import FaultQuotedSpeakers
from .window_title import FaultOneWindowTitle
from .witnesses import WITNESSES

FORMAT = "vn_fault_one_percent:en-literal-percent"
PARENT = "vn_renpy_container:rpyc-character-names"
DIALECT = "rpyc-fault-6.99.13-observed-unlocked-literals-v1"
SIGNATURE = b"RENPY RPC2"
LIMIT = 64*1024**2
MAX_LITERAL = 1024**2


def require(condition, code, message):
    if not condition:
        raise FormatError(code,message)


def percent(value, *, masked):
    token="%%" if masked else "%"
    position=value.find(token)
    before=value[:position].rstrip() if position>0 else ""
    end=position+len(token)
    require(value.count("%")==len(token) and before and before[-1].isdecimal()
            and (end==len(value) or value[end].isspace() or unicodedata.category(value[end]).startswith("P")),
            "control","Keep one literal percentage sign after a number")
    replacement="%" if masked else "%%"
    return value[:position]+replacement+value[end:]


def active(raw, witness):
    require(type(raw) is bytes and 62<=len(raw)<=LIMIT and raw.startswith(SIGNATURE),
            "variant","Expected a bounded exact Fault One RPC2 file")
    old,new,end=(unpack_from("<III",raw,10+i*12) for i in range(3))
    require(old[0]==1 and old[1]==46 and old[2]>0 and new[0]==2 and new[2]>0
            and new[1]==old[1]+old[2] and end==(0,0,0) and new[1]+new[2]==len(raw)-16,
            "source_fingerprint","Unexpected exact Fault One native slot layout")
    inactive, trailer=raw[46:new[1]],raw[-16:]
    require(sha256(inactive).hexdigest()==witness["inactive"] and trailer.hex()==witness["trailer"],
            "source_fingerprint","Expected the exact English Fault One compiled source")
    inflater=zlib.decompressobj()
    try:
        payload=inflater.decompress(raw[new[1]:-16],LIMIT+1)
    except zlib.error as error:
        raise FormatError("compression","Invalid Fault One English compiled stream") from error
    require(len(payload)<=LIMIT and inflater.eof and not inflater.unused_data and not inflater.unconsumed_tail,
            "compression","Expected a bounded complete compiled stream")
    return payload,inactive,trailer


def instructions(payload):
    previous=None
    try:
        for ordinal,(op,argument,offset) in enumerate(genops(payload)):
            require(ordinal<1_000_000,"limit","Fault One instruction count exceeds its native limit")
            if previous is not None:
                index,name,text,start=previous
                yield index,name,text,start,offset
            previous=ordinal,op.name,argument,offset
    except (ValueError,UnicodeError) as error:
        raise FormatError("source_fingerprint","Invalid inert Fault One instruction stream") from error
    require(previous is not None and previous[1]=="STOP" and previous[-1]+1==len(payload),
            "source_fingerprint","Compiled instruction stream has an unexpected terminator")
    index,name,text,start=previous
    yield index,name,text,start,len(payload)


def shape(payload, mutable, *, replace_at=None):
    """Hash every byte except the exact stock normal-codec editable operands."""
    signature = sha256()
    splices = {}
    count = 0
    for ordinal,name,value,start,end in instructions(payload):
        count += 1
        if ordinal in mutable:
            require(name=="BINUNICODE" and type(value) is str,"source_fingerprint","Expected the original editable native operand")
            signature.update(b"\xff"+pack("<I",ordinal))
        else:
            signature.update(b"\xfe"+pack("<I",end-start))
            signature.update(memoryview(payload)[start:end])
        if replace_at is not None and ordinal in replace_at:
            splices[ordinal]=(start,end,value)
    return signature.hexdigest(),count,splices


def recode(raw, scope, cancellation, *, unmask):
    witness=WITNESSES[scope]
    payload,inactive,trailer=active(raw,witness)
    cancellation.check()
    selected=witness["special"]
    proof,count,splices=shape(payload,witness["editable"],replace_at=selected)
    require(proof==witness["shape"] and count==witness["operations"] and splices.keys()==selected.keys(),
            "source_fingerprint","Fault One English instructions changed outside editable literals")
    replacements=[]
    for ordinal,(start,end,literal) in splices.items():
        cancellation.check()
        updated=percent(literal,masked=unmask)
        try:
            encoded=updated.encode("utf8","strict")
        except UnicodeError as error:
            raise FormatError("text","Expected a Unicode native percentage value") from error
        require(len(encoded)<=MAX_LITERAL,"limit","Percentage literal exceeds its native field limit")
        replacements.append((start,end,b"X"+pack("<I",len(encoded))+encoded))
    for start,end,encoded in sorted(replacements,reverse=True):
        payload=payload[:start]+encoded+payload[end:]
    require(len(payload)<=LIMIT,"limit","Fault One active slot exceeds its native bound")
    data=zlib.compress(payload,9)
    output=(SIGNATURE+pack("<III",1,46,len(inactive))+pack("<III",2,46+len(inactive),len(data))
            +bytes(12)+inactive+data+trailer)
    require(len(output)<=LIMIT,"limit","Fault One source exceeds its native extent limit")
    return output, frozenset(selected.values())


class FaultOnePercent:
    api_version=1
    format_id=FORMAT
    version="1.0.0"

    def __init__(self, host):
        self.host=host

    def validate_config(self, config):
        require(isinstance(config,Mapping) and set(config)=={"variant","names","definitions","percent_scope"}
                and type(config["percent_scope"]) is str and config["percent_scope"] in WITNESSES
                and config["variant"]==DIALECT,"config","Expected an exact Fault One English percentage scope")

    def parts(self, raw, config):
        self.validate_config(config)
        cancellation=self.host.invocation.cancellation
        inherited={key:config[key] for key in ("variant","names","definitions")}
        scope=config["percent_scope"]
        encoded,keys=recode(raw,scope,cancellation,unmask=False)
        parent=self.host.formats.parse(PARENT,encoded,inherited)
        require(type(parent) is Document and parent.format_id==PARENT and parent.raw==encoded
                and keys<={unit.key for unit in parent.units},"verification","Pinned normal Ren'Py projection changed")
        return parent,keys,scope,inherited

    @staticmethod
    def display(parent, keys):
        return tuple(replace(unit,source=percent(unit.source,masked=True)) if unit.key in keys else unit
                     for unit in parent.units)

    def parse(self, raw, config):
        parent,keys,_,_=self.parts(raw,config)
        return Document(FORMAT,raw,self.display(parent,keys),None,parent.diagnostics)

    def render(self, document, translations, config):
        require(type(document) is Document and document.format_id==FORMAT and isinstance(translations,Mapping),
                "snapshot","Expected the original native percentage workspace document")
        parent,keys,scope,inherited=self.parts(document.raw,config)
        checked=Document(FORMAT,document.raw,self.display(parent,keys),None,parent.diagnostics)
        expected=len(translations)
        require(document==checked and expected<=len(parent.units),"snapshot","Native procedure document changed")
        accepted={}
        known={row.key for row in parent.units}
        cancellation=self.host.invocation.cancellation
        for key,value in translations.items():
            cancellation.check()
            require(type(key) is str and key in known and key not in accepted and len(accepted)<expected
                    and type(value) is str and len(value)<=MAX_LITERAL,
                    "mapping","Native edits require unique known text keys")
            accepted[key]=percent(value,masked=False) if key in keys else value
        require(len(accepted)==len(translations)==expected and document==checked,
                "snapshot","Native replacement map changed during capture")
        encoded=self.host.formats.render(parent,accepted,inherited)
        if encoded==parent.raw:
            return document.raw
        native,confirmed=recode(encoded,scope,cancellation,unmask=True)
        fresh=self.parse(native,config)
        require(confirmed==keys and fresh.units==self.display(self.host.formats.parse(PARENT,encoded,inherited),keys),
                "verification","Fresh native percentage projection changed")
        return native


def setup(context):
    percent = FaultOnePercent(context.host)
    context.register_format(percent)
    context.register_format(FaultQuotedSpeakers(context.host, percent))
    context.register_format(FaultOneMonologue())
    context.register_format(FaultOneWindowTitle())
