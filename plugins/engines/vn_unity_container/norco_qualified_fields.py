# SPDX-License-Identifier: GPL-3.0-only
"""Preserve qualified NORCO punctuation, substitutions and duplicate padding."""
from collections import defaultdict
from dataclasses import dataclass
from hashlib import sha256
import json

from scriptneko.sdk import Document, FormatError, Unit
from .csv_literals import rows
from .freeze import mapping
from .norco_package import NorcoPackage
from .norco_yarn import NorcoYarn, signature, split_line
from .simple_textasset import decode, encode
from .snapshot import same
from .yarn_bundle import pack, unpack


FORMAT = 'vn_unity_container:norco-yarn-qualified-fields'
PACKAGE = 'vn_unity_container:norco-native-qualified-fields'
SLOTS = {
    'line:0fada1d': ('colon','73b8ff6ec5a08f6563b6a4e905ac62e4e8af67f874fdf961fa34b0b8811c129e'),
    'line:037e0b9': ('currency','20eb92f2c92a9bbd043f9ff6edd81e29a25eaf43670270a2c52e3098be75a810'),
    'line:0ae5ccb': ('currency','dc43b4f430db9ddb2eb5393c0a924d19814b5bcc637559f70b141c3159d63822'),
    'line:0bfe3df': ('currency','80596c6e95ce2e77db778ec066ad428f4def727d0ec4850d98b4677f7e04b596'),
    'line:0828690': ('currency','0219bf4e4a9ef45fe1b04e2693217639231c3ee9d7e3892fb29afd1a8adb38d6'),
    'line:02560ed': ('space','06d1078b66f8bf788ce923df81deef246feb8aec57766a8e5d8484b76568499e'),
}


@dataclass(frozen=True)
class Slot:
    table: int
    start: int
    end: int
    quoted: bool
    native_prefix: str
    native_suffix: str
    speaker: str
    value: str


@dataclass(frozen=True)
class Snapshot:
    protected: int
    fields: tuple


def slot_signature(value,kind):
    if type(value) is not str or value!=value.rstrip(' '):
        return None
    if kind=='colon':
        return signature(value[:-1]) if value.endswith(':') else None
    if kind=='currency':
        return signature(value.replace('${0}','{0}',1)) if value.count('${0}')==1 else None
    return signature(value)


def safe_slots(entries):
    groups,witnesses = defaultdict(list),defaultdict(list)
    for table,(table_key,body) in enumerate(entries):
        native = rows(decode(body).text)
        next(native)
        for _,cells in native:
            if len(cells)!=5 or cells[0].value not in SLOTS:
                continue
            key, cell = cells[0].value,cells[1]
            prefix,speaker,value = split_line(cell.value)
            trimmed = value.rstrip(' ')
            spaces = value[len(trimmed):]
            witnesses[key].append((table_key,prefix,speaker,*(item.value for item in cells[2:]),len(spaces)))
            if speaker:
                groups[key].append(Slot(table,cell.start,cell.end,cell.quoted,prefix,spaces,speaker,trimmed))
    result = []
    for key,copies in groups.items():
        kind,pin = SLOTS[key]
        observed = sha256(json.dumps(witnesses[key],ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
        first = copies[0]
        if (observed==pin and len(copies)==2 and len({(item.speaker,item.value) for item in copies})==1
                and slot_signature(first.value,kind) is not None):
            result.append((key,kind,tuple(copies)))
    return tuple(result)


class NorcoQualifiedFields(NorcoYarn):
    format_id = FORMAT

    def parse(self, raw, config):
        original = NorcoYarn().parse(raw,config)
        selected = safe_slots(original.state.entries)
        existing = {unit.key for unit in original.units}
        extras = tuple((key,kind,copies) for key,kind,copies in selected if key not in existing)
        units = tuple(Unit(key,copies[0].value,speaker=copies[0].speaker,order=len(existing)+index)
                      for index,(key,_,copies) in enumerate(extras))
        protected = original.state.protected-len(units)
        return Document(FORMAT,raw,original.units+units,Snapshot(protected,extras),original.diagnostics if protected else ())

    def render(self, document, translations, config):
        if type(document) is not Document or type(document.raw) is not bytes:
            raise FormatError('snapshot','Invalid NORCO qualified-field document')
        baseline = self.parse(document.raw,config)
        if not same(document,baseline):
            raise FormatError('snapshot','NORCO qualifying fields or source scope changed')
        try:
            changes = mapping(translations)
        except ValueError as error:
            raise FormatError('mapping','Invalid NORCO translations') from error
        extra = {key:(kind,copies[0].value) for key,kind,copies in baseline.state.fields}
        for key,(kind,old) in extra.items():
            if key in changes and slot_signature(changes[key],kind)!=slot_signature(old,kind):
                raise FormatError('controls','Preserve the exact NORCO format and punctuation for this field')
        old_format = NorcoYarn()
        prior = old_format.parse(baseline.raw,config)
        raw = old_format.render(prior,{key:value for key,value in changes.items() if key not in extra},config)
        entries = unpack(raw)
        updates = defaultdict(list)
        for key,_,copies in safe_slots(entries):
            if key not in extra or key not in changes:
                continue
            value = changes[key]
            for slot in copies:
                if value==slot.value:
                    continue
                native = slot.native_prefix+value+slot.native_suffix
                if slot.quoted or ',' in native or '"' in native:
                    native = '"'+native.replace('"','""')+'"'
                updates[slot.table].append((slot.start,slot.end,native))
        if not updates:
            return raw
        result = []
        for table,(key,body) in enumerate(entries):
            if table in updates:
                native = decode(body)
                pieces, cursor = [],0
                for start,end,value in sorted(updates[table]):
                    pieces.extend((native.text[cursor:start],value))
                    cursor = end
                pieces.append(native.text[cursor:])
                body = encode(native,''.join(pieces))
            result.append((key,body))
        output = pack(tuple(result))
        check = self.parse(output,config)
        if [(u.key,u.source,u.speaker) for u in check.units]!=[
                (u.key,changes.get(u.key,u.source),u.speaker) for u in baseline.units]:
            raise FormatError('controls','NORCO qualifying fields changed identity or speaker')
        return output


class NorcoQualifiedPackage(NorcoPackage):
    codec_id = PACKAGE

    def __init__(self,cancellation=None):
        super().__init__(cancellation)
        self.format = NorcoQualifiedFields()
