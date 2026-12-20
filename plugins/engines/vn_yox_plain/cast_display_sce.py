# SPDX-License-Identifier: GPL-3.0-only
"""Use verified cast labels in an opt-in editor view of native MUSICUS! roles."""

from collections.abc import Mapping
from dataclasses import replace
import re

from scriptneko.sdk import Document

from .cast_sce import VARIANT as NATIVE_VARIANT, _aliases
from .sce import fail
from .voice_routines import MusicusGraphicsVoiceSce, code_pin


FORMAT = 'vn_yox_plain:musicus-sce-character-display-names'
VARIANT = 'advppp-musicus-sce-v16-cp932-exact-cast-display-v1'
DISPLAY_NAME = re.compile(r"[A-Za-z][A-Za-z .'-]{0,80}\Z")


# Fixed bytecode fingerprints for two single-speaker native messages.
KEI_UNITS = {'250b43b7c5b488986390a691785f47024a8be602229b708902dc9e5db244e079': 'sce-000b18', '95a7b82b418f88053b35ad0409857ae1e507351399d018ee0f71471e6909c32a': 'sce-0008ef'}

def configuration(config):
    if not isinstance(config,Mapping) or set(config)!={'variant','character_aliases','display_names'} or config['variant']!=VARIANT:
        fail('config','Select the proven MUSICUS! cast display configuration')
    native={'variant':NATIVE_VARIANT,'character_aliases':config['character_aliases']}
    aliases=_aliases(native)
    names=config['display_names']
    if (aliases['30']!='MOB/UNI' or not isinstance(names,Mapping)
            or set(names)!=(aliases.keys()-{'30'})
            or any(type(name) is not str or DISPLAY_NAME.fullmatch(name) is None for name in names.values())
            or len(set(names.values()))!=len(names)):
        fail('config','Expected distinct display names for the 30 unambiguous MUSICUS! roles')
    return native,{aliases[native_id]:name for native_id,name in names.items()}


class MusicusCastDisplaySce:
    api_version=1
    format_id=FORMAT
    version='1.0.0'

    @staticmethod
    def validate_config(config):
        configuration(config)

    @staticmethod
    def _project(document,names):
        held=KEI_UNITS.get(code_pin(document.state[0]))
        if held is not None:
            unvoiced=tuple(unit for unit in document.units if unit.key==held and unit.speaker is None)
            if len(unvoiced)!=1:
                fail('snapshot','The proven unvoiced MUSICUS! line no longer matches')
        units=tuple(replace(unit,speaker='Kei Tsushima') if unit.key==held
                    else replace(unit,speaker=names[unit.speaker]) if unit.speaker in names else unit
                    for unit in document.units)
        return replace(document,format_id=FORMAT,units=units)

    def parse(self,raw,config):
        native,names=configuration(config)
        return self._project(MusicusGraphicsVoiceSce().parse(raw,native),names)

    def render(self,document,replacements,config):
        native,names=configuration(config)
        if type(document) is not Document:
            fail('contract','MUSICUS! cast display requires a native document')
        codec=MusicusGraphicsVoiceSce()
        baseline=codec.parse(document.raw,native)
        if self._project(baseline,names)!=document or baseline.state!=document.state:
            fail('snapshot','MUSICUS! cast display snapshot changed')
        return codec.render(baseline,replacements,native)
