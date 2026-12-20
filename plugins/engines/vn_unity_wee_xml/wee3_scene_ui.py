# SPDX-License-Identifier: GPL-3.0-only
"""Exact WEE3 HD source player captions, retaining the complete component prefix."""
from collections.abc import Mapping
from hashlib import sha256
from struct import pack_into

from .scene_ui import CONFIG as COMMON, PREFIX as COMMON_PREFIX, WeeOptionsLabel
from scriptneko.sdk import Document, FormatError


ID='vn_unity_wee_xml:wee3-scene-option-label'
CONFIG={'variant':'wee3-hd-unity2018-class114-options-v1'}
PREFIX=252
PINS={
    '1d522536dcc63aa85db4bdb6901356a1fb4814b6759688603a6ce0ae5008ea2b',
    '280df4960c73aeabd2c30bf6c28886a159d3337aecb8640af22d0530e509827d',
    '6b9ddba66d5cd3d3d470f3c03a715dd85ea745b078e377439bdc238acb379021',
}


class Wee3SceneLabels:
    api_version=1
    format_id=ID
    version='1.0.0'

    def __init__(self):
        self.common=WeeOptionsLabel()

    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping) or dict(config)!=CONFIG:
            raise FormatError('config','Select the exact WEE3 HD language component layout')

    def parse(self,raw,config):
        self.validate_config(config)
        if (type(raw) is not bytes or not PREFIX+4<len(raw)<=PREFIX+1028
                or sha256(raw[:PREFIX]).hexdigest() not in PINS):
            raise FormatError('variant','This component is outside the verified WEE3 HD option captions')
        # Adapt only the private projection used by the existing text parser.
        # The independently verified WEE3 component and its script PPtr are
        # never modified in the native file.
        common=bytearray(raw[:COMMON_PREFIX])
        pack_into('<q',common,20,467)
        parsed=self.common.parse(bytes(common)+raw[PREFIX:],COMMON)
        if any(character in parsed.units[0].source for character in '<>{}\\'):
            raise FormatError('controls','Expected a literal caption without new formatting controls')
        return Document(ID,raw,parsed.units,parsed)

    def render(self,document,translations,config):
        self.validate_config(config)
        if type(document) is not Document:
            raise FormatError('snapshot','Expected an original WEE3 caption snapshot')
        canonical=self.parse(document.raw,config)
        if canonical!=document:
            raise FormatError('snapshot','WEE3 caption snapshot changed')
        compact=self.common.render(canonical.state,translations,COMMON)
        restored=canonical.raw[:PREFIX]+compact[COMMON_PREFIX:]
        self.parse(restored,config)
        return restored
