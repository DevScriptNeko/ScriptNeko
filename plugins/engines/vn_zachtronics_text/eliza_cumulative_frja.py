# SPDX-License-Identifier: GPL-3.0-only
"""Merge the exact Eliza FR/JA broad and scoped CSV projections in native row order."""

from collections.abc import Mapping
from dataclasses import dataclass, replace
from hashlib import sha256

from scriptneko.sdk import Document, Unit
from .csv_wire import rows
from .eliza_chapter_menu import config as chapter_config
from .eliza_visibility import ElizaVisibilityRoles
from .qualified_literal_cells import (
    CapturedCell, Fragment, csv_field, fail, scoped_cell, substitute, valid,
)
from .snapshot import same
from .ui_lookup import ElizaUiLookup, VARIANT as UI_VARIANT

from .eliza_held_script_fragments import NUMBER_PREFIX, ROOTS, parts


STORY = 'vn_zachtronics_text:eliza-frja-cumulative-story'
UI = 'vn_zachtronics_text:eliza-frja-cumulative-ui'
VARIANT = 'eliza-exact-fr-ja-cumulative-v1'
LOCALES = {'fr':6,'ja':7}
VOICES = {2764:'ch4_000690.ogg',3135:'ch4_003150.ogg',4567:'ch6_002570.ogg',5770:'ch7_001830.ogg'}
UI_PINS = {1:'028f08f0f952cf393337cdbe2da99f90376bca731c198d92e15d0cf6f73acda2',
           7:'62d6f675810bf0e33f4e67d5e781739fa71b826fddda1b49a7d988cdf6ee218e'}
UI_SLOTS = {'fr':(1,7),'ja':(7,)}


@dataclass(frozen=True,slots=True)
class Snapshot:
    base: Document
    held: tuple[CapturedCell, ...]


def locale_for(config):
    if (not isinstance(config,Mapping) or set(config)!={'variant','locale'} or config['variant']!=VARIANT
            or type(config['locale']) is not str or config['locale'] not in LOCALES):
        fail('config','Choose the exact cumulative French or Japanese Eliza column.')
    return config['locale']


def ordered_units(base, extra):
    located = [(int(unit.key.rsplit('-',1)[-1]),unit) for unit in base]
    located.extend(extra)
    if len({unit.key for _,unit in located})!=len(located):
        fail('edition','An Eliza scoped field overlaps with an existing editable field.')
    return tuple(replace(unit,order=order) for order,(_,unit) in enumerate(sorted(located,key=lambda item:item[0])))


def held_wire(record, replacements):
    output = []
    for index,part in enumerate(record.pieces):
        if not isinstance(part,Fragment):
            output.append(part)
            continue
        value = replacements.get(part.key,part.source)
        if not valid(value):
            fail('literal','Expected ordinary text in the reviewed Eliza fragment.')
        after = record.pieces[index+1] if index+1<len(record.pieces) else None
        if isinstance(after,str) and '%' in after and NUMBER_PREFIX.search(value):
            fail('literal','Do not attach a new number to the preserved percentage.')
        output.append(value)
    return csv_field(''.join(output),record.quoted)


class CumulativeProjection:
    api_version,version = 1,'1.0.0'

    @staticmethod
    def validate_config(config):
        locale_for(config)

    def parse(self,raw,config):
        locale = locale_for(config)
        codec,settings = self.base(locale)
        baseline = codec.parse(raw,settings)
        records,added = self.held(baseline.state.text,locale)
        admitted = tuple(unit for unit in baseline.units if unit.key not in self.reserved(locale))
        return Document(self.format_id,raw,ordered_units(admitted,added),Snapshot(baseline,records),baseline.diagnostics)

    def render(self,document,replacements,config):
        if type(document) is not Document or not isinstance(replacements,Mapping) or len(replacements)>100000:
            fail('contract','Expected the combined Eliza CSV snapshot and its replacements.')
        baseline = self.parse(document.raw,config)
        if not same(baseline,document):
            fail('snapshot','Combined Eliza document metadata changed.')
        allowed = {unit.key:unit.source for unit in baseline.units}
        if set(replacements)-allowed.keys():
            fail('key','Unknown cumulative Eliza text key.')
        selected = {key:value for key,value in replacements.items() if value!=allowed[key]}
        if not selected:
            return baseline.raw
        locale = locale_for(config)
        codec,settings = self.base(locale)
        original_keys = {unit.key for unit in baseline.state.base.units}
        prior = {key:value for key,value in selected.items() if key in original_keys}
        raw = codec.render(baseline.state.base,prior,settings) if prior else baseline.raw
        text = raw.decode('utf-8')
        records,_ = self.held(text,locale)
        spans = [(record,held_wire(record,selected)) for record in records
                 if any(isinstance(part,Fragment) and part.key in selected for part in record.pieces)]
        result = substitute(text,spans).encode('utf-8')
        fresh = self.parse(result,config)
        if fresh.units!=tuple(replace(unit,source=selected.get(unit.key,unit.source)) for unit in baseline.units):
            fail('projection','The combined Eliza text or role did not survive fresh decoding.')
        return result


class ElizaCumulativeStory(CumulativeProjection):
    format_id = STORY

    @staticmethod
    def base(locale):
        return ElizaVisibilityRoles(),chapter_config(locale)

    @staticmethod
    def reserved(locale):
        return {f'row-{row:06d}' for row,column in ROOTS if column==LOCALES[locale]}

    @staticmethod
    def held(text,locale):
        column = LOCALES[locale]
        scope = {row:policy for (row,col),policy in ROOTS.items() if col==column}
        records,units = [],[]
        for row,cells in rows(text):
            if row>max(scope):
                break
            if row not in scope:
                continue
            speaker,token = scope[row]
            if len(cells)!=12 or cells[0].value or cells[1].value!=VOICES[row]:
                fail('identity','A reviewed voice line changed its original source path.')
            field = cells[column]
            fragments = parts(row,token,field.value)
            records.append(CapturedCell(field.start,field.end,column==6,fragments))
            units.extend((row,Unit(part.key,part.source,speaker=speaker)) for part in fragments if isinstance(part,Fragment))
        if len(records)!=len(scope):
            fail('edition','A reviewed Eliza story field is missing.')
        return tuple(records),units


class ElizaCumulativeUi(CumulativeProjection):
    format_id = UI

    @staticmethod
    def base(locale):
        return ElizaUiLookup(),{'variant':UI_VARIANT,'column':LOCALES[locale]-1}

    @staticmethod
    def reserved(locale):
        return {f'ui-{row:06d}' for row in UI_SLOTS[locale]}

    @staticmethod
    def held(text,locale):
        column = LOCALES[locale]-1
        scope = UI_SLOTS[locale]
        records,units = [],[]
        for row,cells in rows(text):
            if row>7:
                break
            if row not in scope:
                continue
            if len(cells)!=11 or sha256(cells[0].value.encode()).hexdigest()!=UI_PINS[row]:
                fail('edition','A reviewed Eliza UI lookup key changed.')
            field = cells[column]
            fragments = scoped_cell(row,column,field.value)
            records.append(CapturedCell(field.start,field.end,field.quoted,fragments))
            units.extend((row,Unit(part.key,part.source)) for part in fragments if isinstance(part,Fragment))
        if len(records)!=len(scope):
            fail('edition','A reviewed Eliza UI field is missing.')
        return tuple(records),units
