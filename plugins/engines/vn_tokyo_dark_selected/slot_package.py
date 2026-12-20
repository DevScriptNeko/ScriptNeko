# SPDX-License-Identifier: GPL-3.0-only
"""Rebuild linked English XML and two shared save labels from one stock group."""

from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import json
import unicodedata

from scriptneko.sdk import ArchiveIndex, ArchiveMember, Document, FormatError, Unit

from . import package as xml
from . import slot_labels as labels
from .selected_format import SelectedXML, unwrap


FORMAT_ID = 'vn_tokyo_dark_selected:shared-save-slot-labels'
PACKAGE_ID = 'vn_tokyo_dark_selected:english-with-shared-save-slots'
VIRTUAL_NAME = 'package.nw/shared-save-slot-labels.json'
SLOTS_KEY = 'shared-save-slots'
VARIANT = 'tokyo-dark-shared-save-slot-labels-v1'
FORMAT_CONFIG = {'variant': VARIANT}
PACKAGE_CONFIG = {'variant': VARIANT, 'language': 'english'}
BASE_CONFIG = {'variant': xml.CREDIT_SYMBOL_VARIANT, 'language': 'english'}
KEYS = (labels.DEFAULT, labels.LOAD)
VIRTUAL_LIMIT = 1024
STOCK_LABELS = {labels.DEFAULT: 'Save & Continue', labels.LOAD: 'Load'}


def valid_text(text):
    return (type(text) is str and 1 <= len(text) <= 60 and text == text.strip()
            and all(unicodedata.category(char)[0] != 'C' and char not in '<>&' for char in text))


def valid_value(key,text):
    return valid_text(text) or text==STOCK_LABELS[key]


def normalize_loader(data,runtime):
    """Permit native export readback only when the 18 old operands recover the exact stock SHA."""
    if labels.digest(data)==labels.DATA_SHA:
        return data,STOCK_LABELS
    if labels.digest(runtime)!=labels.RUNTIME_SHA:
        xml.fail('version','The original Construct runtime reference table differs')
    try:
        projection = json.loads(data.decode('utf-8-sig'))
        sheet = projection['project'][6][labels.SHEET][1]
        normalized = data
        values = {}
        for key,coords,operand,object_id,instruction in labels.rows(projection):
            record = labels.at(sheet,coords)
            found = labels.at(record,operand)
            if (record[:3]!=[object_id,instruction,None] or not valid_value(key,found)
                    or values.setdefault(key,found)!=found):
                xml.fail('version','Modified loader does not preserve the coupled save-slot labels')
            previous = labels.encode(record)
            if normalized.count(previous)!=1:
                xml.fail('version','Modified loader has ambiguous save-slot operands')
            labels.at(record,operand[:-1])[operand[-1]] = STOCK_LABELS[key]
            normalized = normalized.replace(previous,labels.encode(record),1)
        if labels.digest(normalized)!=labels.DATA_SHA:
            xml.fail('version','Modified loader differs outside the exact save-slot text operands')
        return normalized,values
    except (ValueError,TypeError,IndexError,KeyError,RecursionError) as error:
        raise xml.GameAssetError('version','Cannot recover the exact stock Construct loader from this output') from error


class TokyoSlotLabels:
    api_version = 1
    version = '1.0.0'
    format_id = FORMAT_ID

    def validate_config(self, config):
        if config != FORMAT_CONFIG:
            raise FormatError('config', 'Select the exact Tokyo Dark save-slot label variant')

    def parse(self, raw, config):
        self.validate_config(config)
        if type(raw) is not bytes or not 0 < len(raw) <= VIRTUAL_LIMIT:
            raise FormatError('limit', 'The save-slot label import exceeds its local bound')
        try:
            values = json.loads(raw)
        except (ValueError, RecursionError) as error:
            raise FormatError('format', 'Invalid save-slot label document') from error
        if (type(values) is not dict or tuple(values) != KEYS or not all(valid_value(key,value) for key,value in values.items())
                or values[KEYS[0]].casefold() == values[KEYS[1]].casefold() or labels.encode(values) != raw):
            raise FormatError('format', 'Expected exactly two independent save-slot labels')
        units = tuple(Unit(key, values[key], order=i) for i,key in enumerate(KEYS))
        return Document(self.format_id, raw, units, state=None)

    def render(self, document, translations, config):
        chosen = xml.members(translations, len(KEYS))
        if type(document) is not Document or document != self.parse(document.raw, config) or set(chosen) - set(KEYS):
            raise FormatError('snapshot', 'Use the verified local save-slot label document')
        if not all(valid_value(key,value) for key,value in chosen.items()):
            raise FormatError('text', 'Save-slot labels must contain short nonempty plain text')
        output = labels.encode({unit.key: chosen.get(unit.key, unit.source) for unit in document.units})
        self.parse(output, config)
        return output


@dataclass(frozen=True)
class Proof:
    loader_sha256: bytes
    original_xml_sha256: bytes
    virtual_xml_sha256: bytes
    virtual_slots_sha256: bytes


class TokyoSlotPackage:
    codec_id = PACKAGE_ID
    api_version = 2
    version = '1.0.0'
    can_write = True

    def __init__(self, cancellation=None):
        self.base = xml.TokyoSelectedPackage(cancellation)

    def validate_config(self, value):
        if value != PACKAGE_CONFIG:
            xml.fail('config','Use the exact English recipe with shared save-slot labels')

    def validate_context(self, value, *, context):
        self.validate_config(value)
        self.base.validate_context(BASE_CONFIG,context=context)
        if context.source_locale != 'en':
            xml.fail('context','This exact optional project uses an English dialogue source')

    def _view(self, sources, value, context):
        self.validate_context(value,context=context)
        cfg, streams, xml_path = self.base.inputs(sources, BASE_CONFIG, context)
        data = self.base.read(streams[xml.DATA],xml.LIMITS[xml.DATA])
        runtime = self.base.read(streams[xml.RUNTIME],xml.LIMITS[xml.RUNTIME])
        baseline,values = normalize_loader(data,runtime)
        parent, original, virtual_xml, document = self.base.fresh(dict(streams,**{xml.DATA:BytesIO(baseline)}),cfg,xml_path)
        original[xml.DATA] = data
        self.base.stable(streams,original)
        assert {key:labels.digest(value.encode('utf-8')) for key,value in STOCK_LABELS.items()}==labels.STOCK
        virtual_slots = labels.encode({key:values[key] for key in KEYS})
        TokyoSlotLabels().parse(virtual_slots,FORMAT_CONFIG)
        proof = Proof(sha256(data).digest(),parent.state.xml_sha256,sha256(virtual_xml).digest(),sha256(virtual_slots).digest())
        index = ArchiveIndex(self.codec_id,(ArchiveMember('dialogue',xml_path,len(virtual_xml)),
                                            ArchiveMember(SLOTS_KEY,VIRTUAL_NAME,len(virtual_slots))),proof)
        return index,streams,original,{'dialogue':virtual_xml,SLOTS_KEY:virtual_slots},document

    def inspect(self, sources, value, *, context):
        return self._view(sources,value,context)[0]

    def _checked(self, sources, index, value, context):
        view = self._view(sources,value,context)
        if (type(index) is not ArchiveIndex or type(index.state) is not Proof or index != view[0]
                or index.state != view[0].state
                or any(index.member(member.key) is not member or member.state is not None for member in index.members)):
            xml.fail('index','Save-slot virtual package snapshot differs from the exact native source')
        return view

    def read_member(self, sources, index, key, output, value, *, context):
        fresh, streams, original, virtual, _document = self._checked(sources,index,value,context)
        if type(key) is not str or key not in virtual:
            xml.fail('unknown_member','Unknown Tokyo Dark editable package member')
        if any(xml.aliases(output,source) for source in streams.values()) or self.base.size(output,len(virtual[key])):
            xml.fail('stream','Member output must be distinct and empty')
        self.base.write(output, virtual[key])
        self.base.stable(streams,original)
        if fresh != index:
            xml.fail('conflict','Virtual package snapshot changed during read')

    def rebuild(self, sources, index, replacements, outputs, value, *, context):
        changes = xml.members(replacements,2)
        targets = xml.members(outputs,3)
        fresh, streams, original, virtual, document = self._checked(sources,index,value,context)
        if labels.digest(original[xml.DATA]) != labels.DATA_SHA:
            xml.fail('version','Native rebuilding requires the exact unmodified Construct loader')
        if set(changes)-virtual.keys() or set(targets)!=set(streams):
            xml.fail('sources','Use all three stock package outputs and only the two declared editable members')
        all_streams = [*streams.values(),*targets.values(),*changes.values()]
        if any(xml.aliases(a,b) for i,a in enumerate(all_streams) for b in all_streams[i+1:]):
            xml.fail('stream','Package source, replacement and output streams must be distinct')
        if any(self.base.size(output,xml.LIMITS.get(name,xml.MAX_XML)) for name,output in targets.items()):
            xml.fail('stream','Every package output must be empty')
        after = dict(original)
        try:
            if 'dialogue' in changes:
                config = xml.format_config(BASE_CONFIG)
                fmt = SelectedXML(self.base.cancellation)
                candidate = self.base.read(changes['dialogue'],xml.MAX_XML+2*1024**2+32)
                edited = fmt.parse(candidate,config)
                if [unit.key for unit in edited.units] != [unit.key for unit in document.units]:
                    xml.fail('opaque_change','The native XML document changed its source unit identities')
                translated = {a.key:b.source for a,b in zip(document.units,edited.units,strict=True) if a.source!=b.source}
                if fmt.render(document,translated,config)!=candidate:
                    xml.fail('opaque_change','Changes outside approved XML text units differ')
                after[fresh.member('dialogue').name],_proof = unwrap(candidate)
            if SLOTS_KEY in changes:
                fmt = TokyoSlotLabels()
                before = fmt.parse(virtual[SLOTS_KEY],FORMAT_CONFIG)
                candidate = self.base.read(changes[SLOTS_KEY],VIRTUAL_LIMIT)
                edited = fmt.parse(candidate,FORMAT_CONFIG)
                translated = {a.key:b.source for a,b in zip(before.units,edited.units,strict=True) if a.source!=b.source}
                if fmt.render(before,translated,FORMAT_CONFIG)!=candidate:
                    xml.fail('opaque_change','Changes outside approved save-slot labels differ')
                if translated:
                    after[xml.DATA] = labels.render(original[xml.DATA], original[xml.RUNTIME], translated)
        except FormatError as error:
            xml.fail('format',f'Invalid Tokyo Dark editable package document ({error.diagnostic.code})')
        self.base.stable(streams,original)
        if index != fresh:
            xml.fail('conflict','Virtual package snapshot changed during rebuild')
        for name,output in targets.items():
            self.base.write(output,after[name])
        self.base.stable(streams,original)
