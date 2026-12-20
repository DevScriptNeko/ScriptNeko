# SPDX-License-Identifier: GPL-3.0-only
"""Isolated SDK projection for the verified English dictionary display fields."""

from collections.abc import Mapping
from dataclasses import replace
from hashlib import sha256
import json

from .compiled import _controls
from scriptneko.sdk import Document, FormatError, Unit

from .amrilato_dictionary_wire import MAX_KEYS, admitted, carrier


FORMAT = 'vn_renpy_container:amrilato-en-dictionary-display'
ROLES = {'ename','ruby'}
DOCUMENT_LIMIT = 3 * 1024**2


def stable_json(records):
    return (json.dumps(records,ensure_ascii=False,separators=(',',':'))+'\n').encode('utf-8')


def identities(fields):
    return sha256(stable_json(sorted((key,source,role) for key,(source,role) in fields.items()))).hexdigest()


def project(keys):
    records = [[key,role,source,source] for key,(source,role) in sorted(keys.items()) if role in ROLES]
    if len(records)!=2901:
        raise FormatError('dictionary_scope','Unexpected number of dictionary display fields')
    return stable_json(records)


def parse_table(raw, pins):
    if (type(raw) is not bytes or not 0<len(raw)<=DOCUMENT_LIMIT
            or type(pins) is not str or len(pins)!=64):
        raise FormatError('dictionary_scope','A bounded and fingerprinted dictionary table is required')
    try:
        rows = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise FormatError('dictionary_scope','The dictionary table is invalid') from error
    if not isinstance(rows,list) or not 1<=len(rows)<=MAX_KEYS:
        raise FormatError('dictionary_scope','The dictionary declaration count differs')
    source,targets = {},{}
    try:
        for row in rows:
            if (not isinstance(row,list) or len(row)!=4 or any(type(value) is not str for value in row)):
                raise ValueError('Invalid dictionary row')
            identity,role,original,display = row
            if (role not in ROLES or sha256(original.encode()).hexdigest()!=identity
                    or identity in source or len(original.encode())>4096 or len(display.encode())>4096
                    or _controls(original) is None or _controls(display)!=_controls(original)
                    or not original.strip() or not display.strip()):
                raise ValueError('Changed dictionary scope or formatting')
            source[identity] = original,role
            if display!=original:
                targets[identity] = display
        if list(source)!=sorted(source) or identities(source)!=pins or stable_json(rows)!=raw:
            raise ValueError('Dictionary source fingerprint or canonical order differs')
    except (ValueError, UnicodeEncodeError) as error:
        raise FormatError('dictionary_scope','A dictionary lookup, role or formatting control differs') from error
    return source,targets


class AmrilatoEnglishDictionary:
    api_version = 1
    version = '1.0.0'
    format_id = FORMAT

    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping) or set(config)!={'source_identity_sha256'} or not isinstance(config['source_identity_sha256'],str):
            raise FormatError('config','Use the exact English dictionary lookup fingerprint')

    def parse(self,raw,config):
        self.validate_config(config)
        fields,changes = parse_table(raw,config['source_identity_sha256'])
        units = tuple(Unit(identity,changes.get(identity,original),order=ordinal)
                      for ordinal,(identity,(original,_)) in enumerate(fields.items()))
        return Document(self.format_id,raw,units,None)

    def render(self,document,translations,config):
        if (type(document) is not Document or self.parse(document.raw,config)!=document
                or not isinstance(translations,Mapping) or len(translations)>MAX_KEYS):
            raise FormatError('dictionary_scope','The dictionary editor snapshot is invalid')
        fields,changes = parse_table(document.raw,config['source_identity_sha256'])
        if not translations.keys()<=fields.keys() or any(type(text) is not str for text in translations.values()):
            raise FormatError('dictionary_scope','An edit targets an unknown dictionary display field')
        updated = {**changes,**translations}
        if all(updated.get(unit.key,unit.source)==unit.source for unit in document.units):
            return document.raw
        result = stable_json([[identity,role,original,updated.get(identity,original)]
                              for identity,(original,role) in fields.items()])
        expected = tuple(replace(unit,source=updated.get(unit.key,unit.source)) for unit in document.units)
        if self.parse(result,config).units!=expected:
            raise FormatError('dictionary_scope','Rendered dictionary fields differ from editor edits')
        return result


def compiled_from_projection(projected, lookup):
    originals,targets = parse_table(projected,lookup)
    return carrier(admitted(originals,targets)) if targets else None
