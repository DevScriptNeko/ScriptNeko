# SPDX-License-Identifier: GPL-3.0-only
"""Resolve Kunado speaker aliases using the stock English display table."""
from dataclasses import replace
from io import BytesIO
import json

from scriptneko.sdk import ArchiveIndex, Document, FormatError, GameAssetError
from .kunado_linked_dictionary import META_MAX, encode_links, envelope, split
from .kunado_linked_package import Snapshot

from .kunado_display_tables import DisplayTable, TABLES, parse_table, visible
from .kunado_display_markers import DisplayMarkerNativePackage, LinkedDisplayMarkerDictionary, LinkedDisplayMarkerPackage


FORMAT = 'vn_kirikiri:kunado-linked-native-display-name-dictionary'
PACKAGE = 'vn_kirikiri:kunado-linked-native-display-name-package'
VARIANT = 'kunado-linked-native-display-name-dictionary-v1'
UI_PATHS = {f'lang/lang_en/{k}.ks': k for k in TABLES}
NAME_PATH = 'lang/lang_en/_nameLang.ks'


def canonical(value):
    return json.dumps(value,ensure_ascii=True,separators=(',',':')).encode('ascii')


def display_values(raw):
    _, fields = parse_table(raw,'_nameLang')
    values = {}
    for alias,field in fields.items():
        value = visible(field)
        if value is None and field['value']:
            raise FormatError('names','Unqualified source character label')
        if value is not None and (len(value)>128 or '\n' in value):
            raise FormatError('names','Source character label exceeds its single-line bounds')
        values[alias] = value or ''
    return values


class LinkedNativeDisplayNameDictionary(LinkedDisplayMarkerDictionary):
    format_id = FORMAT
    variant = VARIANT

    def parse(self, raw, config):
        self.validate_config(config)
        native,metadata = split(raw)
        try:
            data = json.loads(metadata)
            if type(data) is not list or len(data)!=2 or canonical(data)!=metadata:
                raise ValueError()
            links,names = data
            if type(links) is not dict or type(names) is not dict or set(links.values())!=names.keys():
                raise ValueError()
            if any(type(v) is not str or len(v)>128 or '\n' in v or (v and not v.isprintable())
                   for v in names.values()):
                raise ValueError()
        except (ValueError,TypeError,RecursionError) as error:
            raise FormatError('envelope','Invalid canonical native display names') from error
        source = super().parse(envelope(native,encode_links(links)),config)
        units = tuple(replace(item,speaker=(names[item.speaker] or None) if item.speaker else None)
                      for item in source.units)
        return Document(self.format_id,raw,units,source.state)


class NativeDisplayNamePackage(DisplayMarkerNativePackage):
    supports_picker = True

    def text_format(self, name):
        if name in UI_PATHS:
            return DisplayTable(),{'table':UI_PATHS[name]}
        return super().text_format(name)


class LinkedNativeDisplayNamePackage(LinkedDisplayMarkerPackage):
    codec_id = PACKAGE
    native_class = NativeDisplayNamePackage
    validate_config = NativeDisplayNamePackage.validate_config
    validate_context = NativeDisplayNamePackage.validate_context

    def inspect(self, sources, config, *, context):
        indexed = super().inspect(sources,config,context=context)
        candidates = [m for m in indexed.members if m.name==NAME_PATH]
        if len(candidates)!=1 or candidates[0].size>128*1024:
            raise GameAssetError('names','Expected one bounded English name table')
        raw = BytesIO()
        self.base.read_member(sources,indexed.state.base,candidates[0].key,raw,config,context=context)
        labels = display_values(raw.getvalue())
        entries = dict(indexed.state.metadata)
        metadata = {}
        for key,previous in entries.items():
            links = json.loads(previous)
            if not set(links.values()) <= labels.keys():
                raise GameAssetError('names','A source actor has no corresponding English name')
            names = {alias:labels[alias] for alias in sorted(set(links.values()))}
            payload = canonical([links,names])
            if len(payload)>META_MAX:
                raise GameAssetError('limit','Native display-name projection exceeds its byte budget')
            metadata[key] = payload
        members = tuple(replace(m,size=m.size-len(entries[m.key])+len(metadata[m.key]))
                        if m.key in metadata else m for m in indexed.members)
        return ArchiveIndex(self.codec_id,members,Snapshot(indexed.state.base,tuple(metadata.items())))
