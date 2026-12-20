# SPDX-License-Identifier: GPL-3.0-only
"""Edit only role-confirmed English Yarn slots and preserve fallback tables."""
from collections import defaultdict
from dataclasses import dataclass
from hashlib import sha256
import json

from scriptneko.sdk import Document, FormatError, Unit
from .csv_literals import rows
from .freeze import mapping
from .norco_locale_slots import LOCALE_SLOTS
from .norco_qualified_fields import NorcoQualifiedFields, NorcoQualifiedPackage
from .norco_yarn import signature, split_line
from .simple_textasset import decode, encode
from .snapshot import same
from .yarn_bundle import pack, unpack


FORMAT = 'vn_unity_container:norco-yarn-locale-fields'
PACKAGE = 'vn_unity_container:norco-native-locale-fields'


@dataclass(frozen=True)
class Row:
    table: str
    prefix: str
    speaker: str | None
    value: str
    metadata: tuple
    cell: object


@dataclass(frozen=True)
class Snapshot:
    fields: tuple
    protected: int


def row_pin(locale, fallback):
    stock_identity = (locale.table,locale.prefix,locale.metadata,
                      fallback.table,fallback.prefix,fallback.metadata,fallback.value)
    return sha256(json.dumps(stock_identity,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()


def local_rows(entries,admissions,structure):
    slots = defaultdict(dict)
    for table,raw in entries:
        for _,cells in rows(decode(raw).text):
            if len(cells)!=5 or cells[0].value not in admissions:
                continue
            key,cell = cells[0].value,cells[1]
            prefix,speaker,value = split_line(cell.value)
            slots[key][table] = Row(table,prefix,speaker,value,tuple(item.value for item in cells[2:]),cell)
    selected = {}
    for key,tools in slots.items():
        locale,base,identity = admissions[key]
        if set(tools)!={locale,base}:
            raise FormatError('locale_role','NORCO locale and fallback slots changed')
        row,fallback = tools[locale],tools[base]
        if identity!=row_pin(row,fallback) or structure(key,row.value) is None:
            raise FormatError('locale_role','NORCO locale control or fallback identity changed')
        selected[key] = row
    return selected


class NorcoLocaleFields(NorcoQualifiedFields):
    format_id = FORMAT
    role_slots = LOCALE_SLOTS

    @staticmethod
    def role_signature(key,value):
        return signature(value)

    def parse(self, raw, config):
        prior = super().parse(raw,config)
        selected = local_rows(unpack(raw),self.role_slots,self.role_signature)
        retained = tuple(unit for unit in prior.units if unit.key not in selected)
        new_units = tuple(Unit(key,row.value,speaker=row.speaker,order=len(retained)+number)
                          for number,(key,row) in enumerate(selected.items()))
        remaining = prior.state.protected-(len(new_units)+len(retained)-len(prior.units))
        return Document(self.format_id,raw,retained+new_units,Snapshot(tuple(selected.items()),remaining),
                        prior.diagnostics if remaining else ())

    def render(self, document, translations, config):
        if type(document) is not Document or type(document.raw) is not bytes:
            raise FormatError('snapshot','Invalid NORCO locale document')
        baseline = self.parse(document.raw,config)
        if not same(document,baseline):
            raise FormatError('snapshot','NORCO locale projection changed')
        try:
            changes = mapping(translations)
        except ValueError as error:
            raise FormatError('mapping','Invalid NORCO translations') from error
        local = dict(baseline.state.fields)
        for key,row in local.items():
            if key in changes and (self.role_signature(key,changes[key])!=self.role_signature(key,row.value)
                    or split_line(row.prefix+changes[key])[:2]!=(row.prefix,row.speaker)):
                raise FormatError('controls','Preserve NORCO locale control syntax and speaker')
        prior = super().parse(document.raw,config)
        older = NorcoQualifiedFields()
        raw = older.render(prior,{key:value for key,value in changes.items() if key not in local},config)
        entries = unpack(raw)
        patches = defaultdict(list)
        for key,row in local_rows(entries,self.role_slots,self.role_signature).items():
            if key not in changes or changes[key]==row.value:
                continue
            native = row.prefix+changes[key]
            cell = row.cell
            if cell.quoted or ',' in native or '"' in native:
                native = '"'+native.replace('"','""')+'"'
            patches[row.table].append((cell.start,cell.end,native))
        result = []
        for key,body in entries:
            if key in patches:
                native = decode(body)
                text = native.text
                for start,end,value in sorted(patches[key],reverse=True):
                    text = text[:start]+value+text[end:]
                body = encode(native,text)
            result.append((key,body))
        edited = pack(tuple(result))
        fresh = self.parse(edited,config)
        if [(unit.key,unit.source,unit.speaker) for unit in fresh.units]!=[
                (unit.key,changes.get(unit.key,unit.source),unit.speaker) for unit in baseline.units]:
            raise FormatError('snapshot','NORCO locale export changed line identities or speakers')
        return edited


class NorcoLocalePackage(NorcoQualifiedPackage):
    codec_id = PACKAGE

    def __init__(self,cancellation=None):
        super().__init__(cancellation)
        self.format = NorcoLocaleFields()
