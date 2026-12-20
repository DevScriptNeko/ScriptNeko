# SPDX-License-Identifier: GPL-3.0-only
"""Bounded locale-specific in-place fields on the exact Rei UI carrier."""

from collections.abc import Mapping
from hashlib import sha256
from unicodedata import category

from scriptneko.sdk import Document, FormatError, Unit

from .rei_fixed_scope import ASSET, FIELDS, SIZE, IMMUTABLE, STOCK


VERSION = '1.0.0'
OWNER = 'vn_rei_fixed_ui'
FORMAT = OWNER+':fixed-ui'
PROFILE = 'profile_higurashi_rei_fixed_ui'
SPACER = '\u3000'.encode()


def identity(locale):
    return f'{PROFILE}:steam-1941110-{locale}-fixed-ui'


def immutable(raw,locale):
    digest = sha256()
    cursor = 0
    for _,start,stop in FIELDS[locale]:
        digest.update(raw[cursor:start])
        cursor = stop
    digest.update(raw[cursor:])
    return digest.hexdigest()


def legitimate(value):
    return (type(value) is str and bool(value.strip()) and all(not category(char).startswith('C')
            and char not in '{}[]<>' for char in value))


class ReiFixedUI:
    api_version, version, format_id = 1, VERSION, FORMAT

    @staticmethod
    def validate_config(config):
        if (not isinstance(config,Mapping) or set(config)!={'carrier','locale'} or config['carrier']!=ASSET
                or type(config['locale']) is not str or config['locale'] not in FIELDS):
            raise FormatError('config','Select one source language for the exact Rei UI carrier')

    def parse(self,raw,config):
        self.validate_config(config)
        locale = config['locale']
        if type(raw) is not bytes or len(raw)!=SIZE or immutable(raw,locale)!=IMMUTABLE[locale]:
            raise FormatError('variant','The fixed-width Rei UI carrier differs from its known layout')
        units = []
        try:
            for order,(path_id,start,stop) in enumerate(FIELDS[locale]):
                value = raw[start:stop].decode('utf-8')
                if not legitimate(value):
                    raise FormatError('variant','A Rei UI field is not a complete plain literal')
                units.append(Unit(f'ui-{path_id}',value,order=order))
        except UnicodeError as error:
            raise FormatError('encoding','A Rei UI field is not valid UTF-8') from error
        return Document(FORMAT,raw,tuple(units),None)

    def render(self,document,targets,config):
        if type(document) is not Document or not isinstance(targets,Mapping) or type(document.raw) is not bytes:
            raise FormatError('contract','Expected one Rei native UI document')
        if sha256(document.raw).hexdigest()!=STOCK:
            raise FormatError('source_changed','A Rei UI edit requires the exact unmodified Steam carrier')
        original = self.parse(document.raw,config)
        if original!=document or targets.keys()-{row.key for row in original.units}:
            raise FormatError('keys','Keep the original Rei UI slot identity')
        if not targets:
            return original.raw
        edited = bytearray(original.raw)
        for row,(_,start,stop) in zip(original.units,FIELDS[config['locale']],strict=True):
            value = targets.get(row.key,row.source)
            if not legitimate(value):
                raise FormatError('literal','Use a plain UI label without markup or control characters')
            output = value.encode('utf-8')
            original_parts = original.raw[start:stop].split(SPACER)
            replacement_parts = output.split(SPACER)
            if len(output)!=stop-start or list(map(len,original_parts))!=list(map(len,replacement_parts)):
                raise FormatError('size','Keep the original UTF-8 byte width and any full-width separators')
            edited[start:stop] = output
        return bytes(edited)
