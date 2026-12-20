# SPDX-License-Identifier: GPL-3.0-only
"""Exact same-width editing of four independently identified stock Rei display literals."""

from hashlib import sha256

from scriptneko.sdk import Document, FormatError, Unit


FORMAT='vn_rei_managed_ui:fixed-display-literals'
STOCK='29ac319aa6bdf88c4281f9e724c45c436fad5e1f80c5ece8c659c49e75ae41eb'
CAPACITY=696320
IMMUTABLE='5ea5b9cfd8557ef436872182146d4016c00fc25be59b62250bab960ecb4b4a59'
SLOTS={
    'tips-en-fallback':(629922,44,0,'en'),
    'tips-ja-fallback':(629896,24,1,'ja'),
    'shared-loading-prefix':(633648,38,0,'shared'),
    'shared-loading-counter-connective':(633688,8,0,'shared'),
}


def flag(payload):
    # ECMA-335 II.24.2.4 defines the final byte of a #US string.
    return int(any(high or low in (39,45,127) or 1<=low<=8 or 14<=low<=31
                   for low,high in zip(payload[::2],payload[1::2],strict=True)))


def valid(value,payload,span,kind):
    return (len(payload)==span and bool(value.strip()) and value.isprintable()
            and flag(payload)==kind)


class ManagedUI:
    format_id=FORMAT
    version='1.0.0'
    api_version=1

    @staticmethod
    def validate_config(config):
        if set(config)!={'language'} or config['language'] not in ('ja','en'):
            raise FormatError('config','Select one source language for the exact stock Rei managed UI.')

    def parse(self,raw,config):
        self.validate_config(config)
        if type(raw) is not bytes or len(raw)!=CAPACITY:
            raise FormatError('edition','Select the exact stock Rei managed UI assembly.')
        masked=bytearray(raw)
        units=[]
        for key,(at,span,kind,locale) in SLOTS.items():
            end=at+span
            payload=raw[at:end]
            try:
                text=payload.decode('utf-16le')
            except UnicodeError as error:
                raise FormatError('encoding','The managed display string is not valid UTF-16.') from error
            if not valid(text,payload,span,kind):
                raise FormatError('slot','A stock managed display field has an invalid length or metadata flag.')
            masked[at:end]=bytes(span)
            if locale in ('shared',config['language']):
                units.append(Unit(key,text,order=len(units)))
        if sha256(masked).hexdigest()!=IMMUTABLE:
            raise FormatError('edition','The assembly differs outside the reviewed display fields.')
        return Document(FORMAT,raw,tuple(units),config['language'])

    def render(self,document,translations,config):
        if type(document) is not Document or self.parse(document.raw,config)!=document or set(translations)-{u.key for u in document.units}:
            raise FormatError('snapshot','Use the exact original managed display fields from this project.')
        result=bytearray(document.raw)
        for key,target in translations.items():
            at,span,kind,_=SLOTS[key]
            try:
                payload=target.encode('utf-16le') if type(target) is str else b''
            except UnicodeError as error:
                raise FormatError('encoding','Enter valid UTF-16 text.') from error
            if not valid(target,payload,span,kind):
                raise FormatError('slot',f'Use exactly {span//2} UTF-16 code units and retain the original string flag.')
            result[at:at+span]=payload
        return bytes(result)
