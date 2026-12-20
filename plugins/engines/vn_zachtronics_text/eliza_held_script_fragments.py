# SPDX-License-Identifier: GPL-3.0-only
"""Expose exact French and Japanese dialogue around held native script tokens."""

from collections.abc import Mapping
from hashlib import sha256
import re

from scriptneko.sdk import Document, FormatError, Unit
from .csv_wire import rows
from .qualified_literal_cells import (
    CapturedCell, Fragment, csv_field, fail, substitute, valid,
)
from .snapshot import same


FORMAT = 'vn_zachtronics_text:eliza-scoped-voiced-story-fragments'
VARIANT = 'eliza-fr-ja-four-scoped-script-lines-v1'
NORMALIZED = 'c7403db33b70c2baceff7c2b4626c3e140a93d69ae24fc4012034ee8ecc111b4'
ROOTS = {
    (2764,7):('Soren','1%'),
    (3135,7):('Rae','100%'),
    (4567,6):('Maya','_'),
    (5770,7):('Darren','100%'),
}
NUMBER_PREFIX = re.compile(r'\d[ \u00a0\u202f,.，．]*\Z')


def fragment(row,kind,value):
    return Fragment(f'row-{row:06d}-{kind}',value)


def parts(row, token, value):
    if token=='_':
        if value.startswith(token) and valid(value[1:]):
            return token,fragment(row,'body',value[1:])
    else:
        left,freeze,right = value.partition(token)
        if freeze and valid(left) and valid(right) and not NUMBER_PREFIX.search(left):
            return fragment(row,'before-ratio',left),freeze,fragment(row,'after-ratio',right)
    fail('edition','A reviewed voice line changed its protected native token boundaries.')


class ElizaHeldScriptFragments:
    api_version,version,format_id = 1,'1.0.0',FORMAT

    @staticmethod
    def validate_config(config):
        if (not isinstance(config,Mapping) or set(config)!={'variant','column'}
                or config['variant']!=VARIANT or type(config['column']) is not int or config['column'] not in (6,7)):
            fail('config','Select an exact French or Japanese Eliza story column.')

    def parse(self,raw,config):
        self.validate_config(config)
        if type(raw) is not bytes or not 1<=len(raw)<=8*1024**2:
            fail('limit','Expected bounded Eliza story CSV bytes.')
        try:
            text = raw.decode('utf-8')
        except UnicodeDecodeError as error:
            raise FormatError('encoding','Expected strict UTF-8 Eliza story CSV.') from error
        normalized, records, units = [],[],[]
        for row,cells in rows(text):
            if row>5770:
                break
            if len(cells)!=12:
                fail('schema','The reviewed Eliza story column count changed.')
            for column,cell in enumerate(cells):
                position = row,column
                if position not in ROOTS:
                    continue
                role,token = ROOTS[position]
                if cells[0].value or not cells[1].value:
                    fail('identity','A reviewed Eliza voiced line lost its native voice reference.')
                spans = parts(row,token,cell.value)
                record = CapturedCell(cell.start,cell.end,column==6,spans)
                canonical = ''.join('Q' if isinstance(part,Fragment) else part for part in spans)
                normalized.append((record,csv_field(canonical,record.quoted)))
                if column==config['column']:
                    records.append(record)
                    for part in spans:
                        if isinstance(part,Fragment):
                            units.append(Unit(part.key,part.source,order=len(units),speaker=role))
        if len(normalized)!=len(ROOTS) or sha256(substitute(text,normalized).encode('utf-8')).hexdigest()!=NORMALIZED:
            fail('edition','The Eliza story bytes outside the qualified fragments changed.')
        return Document(self.format_id,raw,tuple(units),tuple(records))

    def render(self,document,replacements,config):
        if type(document) is not Document or not isinstance(replacements,Mapping):
            fail('contract','Expected an Eliza story fragment document and replacements.')
        baseline = self.parse(document.raw,config)
        if not same(document,baseline):
            fail('snapshot','Eliza story fragment metadata changed.')
        allowed = {unit.key:unit.source for unit in baseline.units}
        if set(replacements)-allowed.keys() or any(not valid(value) for value in replacements.values()):
            fail('literal','Only text in an admitted Eliza story fragment can be edited.')
        if all(value==allowed[key] for key,value in replacements.items()):
            return baseline.raw
        changes = []
        for record in baseline.state:
            if any(isinstance(part,Fragment) and part.key in replacements for part in record.pieces):
                updated = ''.join(replacements.get(part.key,part.source) if isinstance(part,Fragment) else part
                                  for part in record.pieces)
                changes.append((record,csv_field(updated,record.quoted)))
        text = substitute(baseline.raw.decode('utf-8'),changes).encode('utf-8')
        fresh = self.parse(text,config)
        expected = allowed | dict(replacements)
        if {unit.key:unit.source for unit in fresh.units}!=expected or \
                tuple(unit.speaker for unit in fresh.units)!=tuple(unit.speaker for unit in baseline.units):
            fail('verification','Rendered Eliza text or role did not survive fresh decoding.')
        return text
