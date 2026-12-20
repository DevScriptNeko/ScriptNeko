# SPDX-License-Identifier: GPL-3.0-only
"""Suffixes on native counts localized outside English. Keep the original numeric value."""
from dataclasses import replace
import re
import unicodedata
from scriptneko.sdk import FormatError,Unit
from .additional_labels import layout,sha
from .localized_labels import LocalizedMap,LocalizedText,LocalizedPackage,EXPECTED
from .nosleep_controlled import NativeMap
from . import binary

CONFIG={"variant":"nosleep-v47-measured-labels-v1"}
NAMES={'SystemMessage': ['dialog_063', 'dialog_064', 'dialog_067', 'dialog_068', 'dialog_069'], 'file_profile_ID': ['file_profile_013', 'file_profile_023', 'file_profile_033', 'file_profile_043', 'file_profile_053', 'file_profile_076', 'file_profile_086', 'file_profile_096', 'file_profile_106', 'file_profile_116', 'file_profile_126', 'file_profile_146', 'file_profile_156', 'file_profile_166', 'file_profile_176', 'file_profile_186', 'file_profile_196', 'file_profile_206', 'file_profile_216']}
EXTRA={EXPECTED[name]:keys for name,keys in NAMES.items()}

def number(text):
    if not isinstance(text,str) or len(text)>256:
        raise FormatError("format","Expected a short localized quantity")
    if re.search(r"[+−-]\s*\d",unicodedata.normalize("NFKC",text)):
        raise FormatError("format","Expected an unsigned quantity")
    tokens=re.findall(r"\d+(?:[.,]\d+)?",unicodedata.normalize("NFKC",text))
    if len(tokens)!=1:
        raise FormatError("format","Expected one numeric value")
    return tokens[0].replace(",",".")

class MeasuredMap(LocalizedMap):
    def parse(self,raw,config):
        base=super().parse(raw,config)
        keys=EXTRA.get(layout(raw))
        if keys is None:
            return base
        units=list(base.units)
        entries=list(base.state.entries)
        rows={k:v for k,v,*_ in binary.read_map(base.state.inner)}
        for k in keys:
            number(rows[k])
            identity='entry-'+sha(k.encode('ascii'))
            units.append(Unit(identity,rows[k],order=len(units)))
            entries.append((identity,k))
        return replace(base,units=tuple(units),state=replace(base.state,entries=tuple(entries)))

    def render(self,document,replacements,config):
        result=super().render(document,replacements,config)
        keys=EXTRA.get(layout(document.raw))
        if keys:
            def quantities(raw):
                return {k:number(v) for k,v,*_ in binary.read_map(binary.unpack(raw)) if k in keys}
            if quantities(document.raw)!=quantities(result):
                raise FormatError("format","Preserve the original numeric value")
        return result

class MeasuredText(LocalizedText):
    format_id="vn_nosleep_msgpack:measured-label-text"

    def __init__(self):
        self.base=NativeMap()
        self.base.map=MeasuredMap()

    @staticmethod
    def validate_config(config):
        if dict(config)!=CONFIG:
            raise FormatError("config","Expected the label and counter profile")

class MeasuredPackage(LocalizedPackage):
    codec_id="vn_nosleep_msgpack:measured-label-package"
    text_config=CONFIG

    def __init__(self, check=lambda:None):
        super().__init__(check)
        self.format=MeasuredText()
