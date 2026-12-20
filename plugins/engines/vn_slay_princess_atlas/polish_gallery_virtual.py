# SPDX-License-Identifier: GPL-3.0-only
"""Project four exact local Slay gallery keys without installing blank declarations."""

import ast
from collections.abc import Mapping
from dataclasses import dataclass, replace
from hashlib import sha256
from io import BytesIO
import json
from pickletools import genops
import re
from struct import pack, unpack_from
from zlib import compress

from plugins.vn_renpy_container.archive import RPA3ArchiveCodec
from plugins.vn_renpy_container.compiled_ui import attrs, symbol, ui_controls
from plugins.vn_renpy_container.distant_default_table import pickle_leaf, pickle_node
from scriptneko.sdk import ArchiveIndex, ArchiveMember, Document, FormatError, GameAssetError, Unit

from .polish_ui import SlayPolishUi, graph_of


ARCHIVE_ID = 'vn_slay_princess_atlas:polish-virtual-gallery-rpa'
FORMAT_ID = 'vn_slay_princess_atlas:polish-gallery-fallbacks'
RPA = {'variant':'rpa-3.0-single-segment-data-v1'}
CONFIG = {'variant':'polish-virtual-gallery-fallbacks-v1'}
DIRECT = {'member':'gallery-hints'}
TARGET = 'tl/polish/scripts/_pristine_cut/gallery/gallery_staging.rpyc'
PRODUCER = 'scripts/_pristine_cut/gallery/gallery_staging.rpy'
PINS = {
    PRODUCER:'a26c3ce3026e19da1665d3e29fca7aa2872dd8009053e2639b1e82aac79c5749',
    PRODUCER+'c':'2622456071356f9766254ef0123787fd342316c85e35b4ebfaf808f789a5eb9e',
    TARGET:'34331b3906a9ff684d659d32e99ee7d40346f5103a6e9a11c8dac0d7b8e131d9',
}
KEY_ORDER = (
    '5600d3a6beead8c51c9b0e9e27a3d03f0ee1c1cdac5ac88555647a75364abfd3',
    'a1daf331cc1305e6d589f0bf53fdcc1931b0b97776f860967b4a7611a49eac94',
    'a7abb8c6fe33bc41a54f64dc8462c48b8a213a6e26e9172fcfb4cc31bb78242b',
    'eee3bfd137a6096f052ecb1811ec1090588f63175408ef6f0a2d8d0e993f341d',
)
ASSIGN = re.compile(r'(?m)^[ \t]*(gallery_[a-z0-9_]+)\.items\[(\d+)\]\.hint[ \t]*=[ \t]*_\((.+)\)[ \t]*$')
TAG = re.compile(r'\{\#.*?\}')
MAGIC = b'SN-SLAY-GALLERY\x01'
ALLOCATOR = 2140001019
MAX_NATIVE = 512*1024


def sha(raw):
    return sha256(raw).hexdigest()


def need(ok,message,code='variant'):
    if not ok:
        raise FormatError(code,message)


def source_keys(text):
    values = {}
    for _,_,literal in ASSIGN.findall(text.replace('\r\n','\n')):
        value = ast.literal_eval(literal)
        need(type(value) is str,'Unexpected Slay gallery assignment')
        fingerprint = sha(value.encode())
        if fingerprint in KEY_ORDER:
            need(fingerprint not in values,'Slay gallery assignment was duplicated')
            values[fingerprint] = value
    return values


def recover_keys(source,compiled):
    need(sha(source)==PINS[PRODUCER] and sha(compiled)==PINS[PRODUCER+'c'],'Original Slay gallery producer differs')
    declared = source_keys(source.decode('utf-8-sig'))
    _,graph = graph_of(compiled)
    native = {}
    for node in graph.nodes:
        if node.kind=='unicode' and '.hint = _(' in node.value:
            group = source_keys(node.value)
            need(not native.keys()&group.keys(),'Duplicate native Slay lookup producer')
            native.update(group)
    need(native==declared and set(native)==set(KEY_ORDER),'Slay source and RPYC lookup keys differ')
    keys = tuple(declared[identity] for identity in KEY_ORDER)
    need(all((controls:=ui_controls(text,'translation')) is not None and controls[1] for text in keys),
         'Slay gallery lookup lacks editable text')
    return keys


def native_rows(raw):
    for _,old,new in native_entries(raw):
        yield old,new


def native_entries(raw):
    _,graph = graph_of(raw)
    ordinal = 0
    for index in range(len(graph.nodes)):
        if symbol(graph,index)!=('renpy.ast','TranslateString'):
            continue
        identity = f'ui-string-{ordinal:06d}'
        ordinal += 1
        fields = attrs(graph,index)
        need(fields is not None and {'language','old','new','name'}<=fields.keys(),'Invalid Slay lookup state')
        language,old,new = (graph.nodes[fields[key][0]] for key in ('language','old','new'))
        if language.value=='polish':
            need(language.kind==old.kind==new.kind=='unicode','Expected native Polish string fields')
            yield identity,old.value,new.value


def table(raw):
    frame,graph = graph_of(raw)
    top = graph.nodes[graph.root]
    need(top.kind=='tuple' and len(top.children)==2,'Unexpected Slay RPYC root')
    sequence = graph.nodes[top.children[1]]
    need(sequence.kind=='list' and [symbol(graph,item) for item in sequence.children]==[('renpy.ast','Init')]*3+[('renpy.ast','Return')],
         'Unexpected Slay translation initialization')
    owner = sequence.children[0]
    fields = attrs(graph,owner)
    need(fields is not None and 'block' in fields,'Missing the Slay lookup record block')
    block = graph.nodes[fields['block'][0]]
    need(block.kind=='list' and 369<=len(block.children)<=373 and
         all(symbol(graph,item)==('renpy.ast','TranslateString') for item in block.children),'Unexpected Slay translation fields')
    last_state = graph.nodes[graph.nodes[block.children[-1]].state]
    first_state = graph.nodes[graph.nodes[owner].state]
    positions = [at for op,_,at in genops(frame.payload) if op.name=='APPENDS' and last_state.stop<=at<first_state.start]
    need(len(positions)==1 and frame.payload[positions[0]-1:positions[0]+1]==b'be','Invalid Slay record append boundary')
    first = attrs(graph,block.children[0])
    location = graph.nodes[first['filename'][0]].value
    need(type(location) is str and location.endswith(TARGET.removesuffix('c')),'Unexpected Slay Polish table path')
    names = set()
    for item in block.children:
        fields = attrs(graph,item)
        identity = graph.nodes[fields['name'][0]]
        names.add(tuple(graph.nodes[value].value for value in identity.children))
    return frame,positions[0],location,names


def attach(raw,keys,targets):
    wanted = [(key,value) for key,value in zip(keys,targets,strict=True) if value]
    if not wanted:
        return raw
    rows = tuple(native_rows(raw))
    previous = dict(rows)
    need(len(previous)==len(rows) and not ({*keys,*(TAG.sub('',key) for key in keys)}&previous.keys()),
         'A Slay Polish fallback key is already defined')
    frame,offset,location,names = table(raw)
    additions = []
    for ordinal,(key,value) in enumerate(wanted,1):
        line = 30000+2*ordinal
        identity = (location,ALLOCATOR,ordinal)
        need(identity not in names,'A generated Slay lookup identity already exists')
        fields = {'language':'polish','old':key,'new':value,'newloc':(location,line+1),'name':identity,
                  'filename':location,'linenumber':line,'next':None}
        additions.append(pickle_node('TranslateString',{name:pickle_leaf(value) for name,value in fields.items()}))
    inserted = b''.join(additions)
    payload = frame.payload[:offset]+inserted+frame.payload[offset:]
    active = compress(payload,9)
    revised = (b'RENPY RPC2'+pack('<III',1,46,len(frame.inactive))+pack('<III',2,46+len(frame.inactive),len(active))
               +bytes(12)+frame.inactive+active+frame.trailer)
    reopened,_,_,_ = table(revised)
    observed = tuple(native_rows(revised))
    need(len(observed)==len(rows)+len(wanted) and dict(observed)=={**previous,**dict(wanted)}
         and reopened.payload[:offset]+reopened.payload[offset+len(inserted):]==frame.payload
         and reopened.inactive==frame.inactive and reopened.trailer==frame.trailer,
         'Native Slay fallback rebuild altered existing records','verification')
    return revised


def encode(raw,keys,targets):
    joined = json.dumps([keys,targets],ensure_ascii=False,separators=(',',':')).encode()
    return MAGIC+pack('<I',len(raw))+raw+joined


def unpack(raw):
    need(type(raw) is bytes and raw.startswith(MAGIC) and len(MAGIC)+4<len(raw)<=MAX_NATIVE,
         'Use the locally projected Slay gallery document')
    length, = unpack_from('<I',raw,len(MAGIC))
    start = len(MAGIC)+4
    need(0<length<len(raw)-start,'Invalid Slay virtual gallery source length')
    before = raw[start:start+length]
    try:
        keys,targets = json.loads(raw[start+length:].decode('utf8'))
    except (ValueError,UnicodeError,TypeError,RecursionError) as error:
        raise FormatError('variant','Invalid Slay gallery projection data') from error
    need(type(keys) is list and type(targets) is list and len(keys)==len(targets)==4
         and all(type(text) is str and len(text.encode())<=4096 for text in [*keys,*targets]),'Invalid Slay gallery strings')
    need(tuple(sha(text.encode()) for text in keys)==KEY_ORDER and encode(before,keys,targets)==raw,
         'Slay virtual fallback keys or encoding differ')
    for source,target in zip(keys,targets,strict=True):
        old = ui_controls(source,'translation')
        new = ui_controls(target,'translation')
        need(not target or (old is not None and new is not None and new[1] and old[0]==new[0] and source!=target),
             'Slay gallery translation cannot change embedded controls','control')
    return before,tuple(keys),tuple(targets)


def unit_id(identity):
    return 'slay-gallery-untranslated-'+identity


class SlayGalleryFallbacks:
    api_version = 1
    version = '1.0.0'
    can_write = True
    format_id = FORMAT_ID

    def validate_config(self, config):
        need(config==CONFIG,'Select the exact Slay Polish gallery fallback projection','config')

    def parse(self, raw, config):
        self.validate_config(config)
        stock,keys,targets = unpack(raw)
        original = SlayPolishUi().parse(stock,DIRECT)
        units = original.units+tuple(Unit(unit_id(identity),target or key,order=len(original.units)+ordinal)
            for ordinal,(identity,key,target) in enumerate(zip(KEY_ORDER,keys,targets,strict=True)))
        return Document(self.format_id,raw,units,sha(raw),original.diagnostics)

    def render(self, document, translations, config):
        need(type(document) is Document and isinstance(translations,Mapping) and len(translations)<=304,
             'Use the original Slay gallery document')
        checked = self.parse(document.raw,config)
        need(checked==document,'Original Slay gallery snapshot changed')
        known = {unit.key for unit in checked.units}
        need(set(translations)<=known and all(type(value) is str for value in translations.values()),
             'Unknown Slay gallery translation key or value')
        stock,keys,targets = unpack(document.raw)
        engine = SlayPolishUi()
        base = engine.parse(stock,DIRECT)
        prior = engine.render(base,{unit.key:translations[unit.key] for unit in base.units if unit.key in translations},DIRECT)
        desired = tuple('' if target==source or not target.strip() else target for source,target in (
            (key,translations.get(unit_id(identity),old)) for identity,key,old in zip(KEY_ORDER,keys,targets,strict=True)))
        outcome = encode(prior,keys,desired)
        self.parse(outcome,config)
        return outcome

    def validate_native_replacement(self, candidate, canonical, config):
        self.parse(canonical,config)
        need(candidate==canonical,'Native Slay gallery workspace differs from its canonical edit','native_replacement')


def reproject(stock,physical,keys):
    if physical==stock:
        return encode(stock,keys,('',)*4)
    engine = SlayPolishUi()
    original = engine.parse(stock,DIRECT)
    original_rows = {identity:(old,new) for identity,old,new in native_entries(stock)}
    stock_keys = {old for old,_ in original_rows.values()}
    rows = tuple(native_rows(physical))
    values = dict(rows)
    need(len(values)==len(rows) and stock_keys<=values.keys()<=stock_keys|set(keys),
         'Unexpected native Slay Polish lookup keys','verification')
    changes = {}
    for unit in original.units:
        key,original_value = original_rows[unit.key]
        if original_value!=values[key]:
            changes[unit.key] = values[key]
    edited = engine.render(original,changes,DIRECT)
    targets = tuple(values.get(key,'') for key in keys)
    projected = encode(edited,keys,targets)
    SlayGalleryFallbacks().parse(projected,CONFIG)
    need(attach(edited,keys,targets)==physical,'Native Slay gallery does not match its canonical projection','verification')
    return projected


@dataclass(frozen=True,slots=True)
class Snapshot:
    index: ArchiveIndex
    table: ArchiveMember
    projected: ArchiveMember
    stock: bytes
    physical: bytes
    virtual: bytes


class SlayVirtualGalleryRpa:
    api_version = 1
    version = '1.0.0'
    can_write = True
    batch_read_api_version = 1
    codec_id = ARCHIVE_ID

    def __init__(self):
        self.native = RPA3ArchiveCodec()

    def validate_config(self, config):
        if (not isinstance(config,Mapping) or set(config)!={'variant','stock_offset','stock_member_bytes','stock_archive_bytes'}
                or config['variant']!=CONFIG['variant'] or type(config['stock_offset']) is not int
                or type(config['stock_archive_bytes']) is not int or type(config['stock_member_bytes']) is not int
                or not 0<config['stock_member_bytes']<=MAX_NATIVE
                or not 34<=config['stock_offset']<=config['stock_archive_bytes']-config['stock_member_bytes']):
            raise GameAssetError('config','Select the exact Slay Polish virtual gallery archive')

    def inspect(self, source, config):
        self.validate_config(config)
        index = self.native.inspect(source,RPA)
        selected = {row.name:row for row in index.members if row.name in PINS}
        if set(selected)!=set(PINS) or any(row.size>MAX_NATIVE for row in selected.values()):
            raise GameAssetError('source_fingerprint','Missing one of the exact Slay gallery witnesses')
        raw = {}
        for name,member in selected.items():
            with BytesIO() as content:
                self.native.read_member(source,index,member.key,content,RPA)
                raw[name] = content.getvalue()
        try:
            target = selected[TARGET]
            with BytesIO() as captured:
                self.native.copy(source,config['stock_offset'],config['stock_member_bytes'],captured)
                stock = captured.getvalue()
            need(sha(stock)==PINS[TARGET],'Original Polish gallery lookup table differs')
            physical = raw[TARGET]
            if physical==stock:
                need(target.state.offset==config['stock_offset'],'Original Slay Polish lookup extent differs')
            else:
                need(index.state.size>config['stock_archive_bytes'] and target.state.offset>=config['stock_archive_bytes'],
                     'Edited Slay Polish lookup table escaped the native append region')
            keys = recover_keys(raw[PRODUCER],raw[PRODUCER+'c'])
            virtual = reproject(stock,physical,keys)
            need(len(SlayGalleryFallbacks().parse(virtual,CONFIG).units)==304,'Unexpected Polish gallery projection size')
        except (FormatError,UnicodeError,SyntaxError,TypeError,ValueError) as error:
            raise GameAssetError('source_fingerprint','Slay gallery native input or authored keys differ') from error
        member = selected[TARGET]
        projection = ArchiveMember(member.key,member.name,len(virtual))
        rows = tuple(projection if row is member else row for row in index.members)
        return ArchiveIndex(self.codec_id,rows,Snapshot(index,member,projection,stock,physical,virtual))

    def checked(self,index,config):
        self.validate_config(config)
        if (type(index) is not ArchiveIndex or index.codec_id!=self.codec_id or type(index.state) is not Snapshot
                or index.member(index.state.table.key) is not index.state.projected):
            raise GameAssetError('index','Expected the current Slay virtual gallery archive')
        return index.state

    def read_member(self,source,index,key,output,config):
        state = self.checked(index,config)
        if key!=state.table.key:
            return self.native.read_member(source,state.index,key,output,RPA)
        with BytesIO() as stock:
            self.native.read_member(source,state.index,key,stock,RPA)
            if stock.getvalue()!=state.physical:
                raise GameAssetError('source_changed','Original Polish gallery table changed')
        self.native.output(source,output)
        self.native.write(output,state.virtual)

    def read_members(self,source,index,member_keys,open_output,config):
        state = self.checked(index,config)
        keys = tuple(member_keys)
        key = state.table.key
        if key not in keys:
            return self.native.read_members(source,state.index,keys,open_output,RPA)
        split = keys.index(key)
        if split:
            self.native.read_members(source,state.index,keys[:split],open_output,RPA)
        with open_output(key) as output:
            self.read_member(source,index,key,output,config)
        if split+1<len(keys):
            self.native.read_members(source,state.index,keys[split+1:],open_output,RPA)

    def rebuild(self,source,index,replacements,output,config):
        state = self.checked(index,config)
        if state.stock!=state.physical or state.index.state.size!=config['stock_archive_bytes']:
            raise GameAssetError('source_fingerprint','Rebuild requires the original Slay archive')
        queued = dict(replacements)
        key = state.table.key
        if key in queued:
            fresh = self.inspect(source,config)
            if fresh.state.virtual!=state.virtual or fresh.members!=index.members:
                raise GameAssetError('source_changed','Slay gallery witnesses changed before export')
            queued[key].seek(0)
            staged = queued[key].read(MAX_NATIVE+1)
            try:
                engine = SlayGalleryFallbacks()
                start = engine.parse(state.virtual,CONFIG)
                final = engine.parse(staged,CONFIG)
                need(tuple(unit.key for unit in start.units)==tuple(unit.key for unit in final.units),'Slay lookup keys changed')
                changes = {old.key:new.source for old,new in zip(start.units,final.units,strict=True) if old.source!=new.source}
                need(engine.render(start,changes,CONFIG)==staged,'Slay export was not canonically rebuilt')
                base,keys,targets = unpack(staged)
                queued[key] = BytesIO(attach(base,keys,targets))
            except (FormatError,ValueError,TypeError) as error:
                raise GameAssetError('native_replacement','Slay gallery patch differs from its edited lookup values') from error
        self.native.rebuild(source,state.index,queued,output,RPA)
