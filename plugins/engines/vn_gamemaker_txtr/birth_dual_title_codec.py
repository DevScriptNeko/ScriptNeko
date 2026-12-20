# SPDX-License-Identifier: GPL-3.0-only
"""An exact-stock display-only flowchart member beside the normal Birth archive."""

from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
import json
from struct import iter_unpack, pack, pack_into
from tempfile import TemporaryFile

from scriptneko.sdk import ArchiveIndex, ArchiveMember, Document, Unit

from .birth_archive import MEMBER_NAME as BODY_NAME, TEXT as BODY
from .birth_code import CONTROL, strg, value
from .birth_confirmation_descriptions_codec import BirthConfirmationDescriptionsArchive, VARIANT as BASE_VARIANT
from .birth_dual_title_sites import OPERANDS as DISPLAY_SITES, REFERENCE_CELLS, STOCK_SHA256, STRING_EXTENTS
from .birth_extended_ui_codec import letter_predicates, number_sha, numbers
from .birth_flowchart_comparison_sites import TITLE_SLOTS
from .birth_flowchart_identity import OPERANDS as IDENTITY_FIELDS, matrix_signature
from .birth_format import CONFIG as BODY_CONFIG, fail, projection, text_body
from .prefix_archive import _closed_output, _empty_output, _separate, _size, _write, configuration
from .prefix_wire import mapping, require


FORMAT = 'vn_gamemaker_txtr:birth-flowchart-display-titles'
ARCHIVE = 'vn_gamemaker_txtr:form-birth-double-flowchart-titles'
VARIANT = 'form-gamemaker17-birth-flowchart-display-split-v1'
FORMAT_CONFIG = {'variant': VARIANT}
BASE_CONFIG = {'variant': BASE_VARIANT}
MEMBER = 'flowchart-display-titles'
NAME = 'dialogue/flowchart-labels.json'
KEYS = {f'flowchart-{slot:05d}': slot for slot in sorted(DISPLAY_SITES)}
MAX_PROJECTION = 64*1024
BLOCK = 4*1024**2


def encode(text):
    return json.dumps(text, ensure_ascii=False, separators=(',', ':')).encode('utf-8')


class BirthFlowchartDisplayTitles:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'

    def validate_config(self, config):
        if dict(config) != FORMAT_CONFIG:
            fail('config', 'Select the verified display-only flowchart captions')

    def parse(self, raw, config):
        self.validate_config(config)
        if type(raw) is not bytes or not 1 <= len(raw) <= MAX_PROJECTION:
            fail('limit', 'Birth flowchart caption projection exceeds its limit')
        try:
            values = json.loads(raw.decode('utf-8'))
        except (ValueError, RecursionError):
            fail('layout', 'Birth flowchart caption projection is malformed')
        if (type(values) is not dict or tuple(values) != tuple(KEYS)
                or any(type(text) is not str or not text_body(text) for text in values.values())
                or encode(values) != raw):
            fail('layout', 'Birth flowchart caption keys or encoding differ')
        return Document(FORMAT, raw, tuple(Unit(key, value, order=i) for i,(key,value) in enumerate(values.items())), None)

    def render(self, document, replacements, config):
        source = self.parse(document.raw, config)
        if source != document or set(replacements)-KEYS.keys():
            fail('snapshot', 'Birth flowchart caption projection changed')
        result = {unit.key:unit.source for unit in source.units}
        for key, text in replacements.items():
            try:
                encoded = text.encode('utf-8') if type(text) is str else b''
            except UnicodeError:
                fail('encoding', 'Birth flowchart labels must be valid UTF-8')
            if not 1 <= len(encoded) <= 512 or not text_body(text) or '||' in text or CONTROL.search(text):
                fail('literal', 'Birth flowchart labels must contain bounded plain text')
            if numbers(text) != numbers(result[key]):
                fail('control', 'Birth flowchart labels must preserve their native number sequence')
            result[key] = text
        encoded = encode(result)
        self.parse(encoded, config)
        return encoded


def canonical_table(base, values):
    table = bytearray(pack('<I', len(values)) + bytes(len(values)*4))
    pointers = []
    for i, text in enumerate(values):
        pointer = base + len(table)
        raw = text.encode('utf-8')
        pointers.append(pointer+4)
        pack_into('<I', table, 4+i*4, pointer)
        table.extend(pack('<I',len(raw))+raw+b'\0')
    table.extend(bytes((-(base+len(table)))%128))
    return bytes(table), tuple(pointers)


def _check_display_identity(old, proposed):
    fields = IDENTITY_FIELDS | set(TITLE_SLOTS) | {111}
    baseline = {slot:old[slot] for slot in fields}
    translated = baseline | proposed
    for fn, args in ((matrix_signature, (TITLE_SLOTS,)), (letter_predicates,(TITLE_SLOTS,111)), (number_sha,(TITLE_SLOTS,))):
        require(fn(baseline,*args) == fn(translated,*args), 'control', 'A flowchart caption changes native navigation or numbering')


def _tail_offsets(source, known, delta):
    references = {}
    for chunk in known.state.chunks[-2:]:
        kind, _, start, end = chunk
        source.seek(start)
        count = value(source.read(4),0)
        require(0 < count <= 4096 and start+4+4*count < end,'layout','Native media directory exceeds its chunk')
        pointers = tuple(ptr for (ptr,) in iter_unpack('<I',source.read(count*4)))
        require(len(pointers) == count and pointers == tuple(sorted(set(pointers))), 'layout', 'Native media members are not ordered')
        for i, pointer in enumerate(pointers):
            require(start+4+4*count <= pointer < end,'layout','Native media pointer exceeds its chunk')
            references[start+4+i*4] = pointer+delta
            source.seek(pointer)
            if kind == 'TXTR':
                image = value(source.read(12),8)
                require(pointer < image < end and image%128 == 0,'layout','Native texture address is invalid')
                references[pointer+8] = image+delta
            else:
                require(pointer%4 == 0 and pointer+4+value(source.read(4),0) <= end,'layout','Native audio extent is invalid')
    return references


def _rewrite(codec, source, output, size, edits):
    digest = codec._scan(source,size)
    baseline = codec._parse(source,size,digest)
    require(tuple(c[0] for c in baseline.state.chunks[-3:]) == ('STRG','TXTR','AUDO'),'layout','Unexpected final native chunks')
    _,_,base,stop = baseline.state.chunks[-3]
    raw = codec._read(source,base,stop-base,size)
    before = strg(raw,base)
    values = tuple(s for _,_,s in before)
    _check_display_identity(values,edits)
    extended = values + tuple(edits[slot] for slot in sorted(edits))
    packed, new_pointers = canonical_table(base,extended)
    delta = len(packed)-len(raw)
    require(0 < len(packed) <= 2*1024**2 and abs(delta) < 2*1024**2 and delta%128 == 0,
        'layout','Native flowchart label expansion exceeds its limit')
    moves = {base+row[0]+4:new_pointers[i] for i,row in enumerate(before)}
    source.seek(0)
    prefix = bytearray(source.read(base))
    require(len(prefix) == base,'stream','Native metadata prefix is truncated')
    for at, address in REFERENCE_CELLS:
        require(value(prefix,at) == address and address in moves,'layout','A typed stock string reference differs')
        pack_into('<I',prefix,at,moves[address])
    for i, slot in enumerate(sorted(edits),len(values)):
        at = DISPLAY_SITES[slot]
        require(value(prefix,at) == slot and value(prefix,at-4) == 0xc0060000,'layout','A verified display operand differs')
        pack_into('<I',prefix,at,i)
    pack_into('<I',prefix,4,size+delta-8)
    pack_into('<I',prefix,base-4,len(packed))
    suffix_edits = _tail_offsets(source,baseline,delta)
    _write(output,prefix)
    _write(output,packed)
    source.seek(stop)
    for position in range(stop,size,BLOCK):
        codec.check()
        length = min(BLOCK,size-position)
        block = bytearray(source.read(length))
        require(len(block)==length,'stream','Native media suffix is truncated')
        for at, address in suffix_edits.items():
            if position <= at < position+length:
                pack_into('<I',block,at-position,address)
        _write(output,block)
    new_size = size+delta
    fresh = codec._parse(output,new_size,codec._scan(output,new_size))
    require(tuple((m.key,m.state.digest) for m in fresh.members) == tuple((m.key,m.state.digest) for m in baseline.members),
        'verify','Native flowchart relocation changes the atlas set')
    reread = codec._read(output,base,len(packed),new_size)
    require(tuple(s for _,_,s in strg(reread,base)) == extended,'verify','Native flowchart captions did not reopen')
    return new_size


def _fixed_projection(base, rows):
    raw = bytearray(STRING_EXTENTS[-1])
    pack_into('<I',raw,0,len(rows))
    for i,(text,start,stop) in enumerate(zip(rows,STRING_EXTENTS[:-1],STRING_EXTENTS[1:],strict=True)):
        encoded = text.encode('utf-8')
        require(len(encoded) <= stop-start-5,'layout','A native fixed dialogue field changed its supported capacity')
        pack_into('<I',raw,4+i*4,base+start)
        raw[start:start+4+len(encoded)] = pack('<I',len(encoded))+encoded
    return bytes(raw)


@dataclass(frozen=True)
class State:
    native: ArchiveIndex
    inherited: ArchiveIndex | None
    body: bytes
    captions: bytes


class BirthFlowchartDisplayArchive:
    api_version = 1
    codec_id = ARCHIVE
    version = '1.0.0'
    can_write = True
    batch_read_api_version = 1

    def __init__(self, checkpoint=lambda:None):
        self.codec = BirthConfirmationDescriptionsArchive(checkpoint)
        self.wire = self.codec.base
        self.text = BirthFlowchartDisplayTitles()

    def validate_config(self, config):
        configuration(config, VARIANT)

    def _index(self, physical, size, digest):
        native = self.wire._parse(physical,size,digest)
        chunks = {key:(start,stop) for key,_,start,stop in native.state.chunks}
        base,stop = chunks['STRG']
        data = self.wire._read(physical,base,stop-base,size)
        raw = strg(data,base)
        values = tuple(s for _,_,s in raw)
        count = len(STRING_EXTENTS)-1
        require(count <= len(raw) <= count+len(KEYS),'layout','Birth flowchart string count differs')
        original = None
        if len(raw)==count:
            original, body = self.codec.inspect_private(physical,size,digest)
            if digest!=STOCK_SHA256:
                original = None
            captions = encode({key:values[slot] for key,slot in KEYS.items()})
        else:
            source = values[:count]
            canonical,pointers = canonical_table(base,values)
            require(canonical==data,'layout','Birth flowchart titles do not follow the canonical native ordering')
            physical.seek(0)
            prefix = physical.read(base)
            old_ref = {base+4+start:i for i,start in enumerate(STRING_EXTENTS[:-1])}
            for at,address in REFERENCE_CELLS:
                require(address in old_ref and value(prefix,at)==pointers[old_ref[address]],
                    'layout','A native fixed string reference changed logical identity')
            code,code_stop = chunks['CODE']
            functions,func_stop = chunks['FUNC']
            prior_code = bytearray(prefix[code:code_stop])
            prior_functions = bytearray(prefix[functions:func_stop])
            for at,address in REFERENCE_CELLS:
                if code <= at < code_stop:
                    pack_into('<I',prior_code,at-code,address)
                elif functions <= at < func_stop:
                    pack_into('<I',prior_functions,at-functions,address)
            new = {}
            for slot,position in sorted(DISPLAY_SITES.items()):
                native_id = value(prefix,position)
                if native_id==slot:
                    continue
                require(native_id==count+len(new) and native_id<len(values), 'layout','A display label has an unverified native ID')
                new[slot] = values[native_id]
                pack_into('<I',prior_code,position-code,slot)
            require(len(new)==len(values)-count,'layout','Native display labels and operands disagree')
            _check_display_identity(source,new)
            restored = _fixed_projection(base,source)
            selected = self.codec.qualify_text(restored,base,bytes(prior_code),code,bytes(prior_functions))
            body = projection(base,selected,restored)
            captions = encode({key:new.get(slot,source[slot]) for key,slot in KEYS.items()})
        self.codec.text.parse(body,BODY_CONFIG)
        self.text.parse(captions,FORMAT_CONFIG)
        members = native.members+(ArchiveMember(BODY,BODY_NAME,len(body)),ArchiveMember(MEMBER,NAME,len(captions)))
        return ArchiveIndex(ARCHIVE,members,State(native,original,body,captions))

    def inspect(self, source, config):
        self.validate_config(config)
        with self.wire._snapshot(source) as private:
            return self._index(*private)

    def _checked(self, source, index, config):
        require(type(index) is ArchiveIndex and index == self.inspect(source,config),'index','Birth flowchart snapshot differs')
        return index.state

    def read_member(self, source, index, key, output, config):
        @contextmanager
        def opened(_):
            yield output
        self.read_members(source,index,(key,),opened,config)

    def read_members(self, source, index, keys, open_output, config):
        self.validate_config(config)
        require(type(keys) is tuple and len(set(keys)) == len(keys),'key','Birth flowchart members must be unique')
        require(set(keys) <= {member.key for member in index.members},'key','Unknown Birth flowchart member')
        with self.wire._snapshot(source) as private:
            physical,size,_ = private
            fresh = self._index(*private)
            require(fresh==index,'index','Birth flowchart snapshot differs')
            for key in keys:
                member = fresh.member(key)
                if key == MEMBER:
                    raw = fresh.state.captions
                elif key == BODY:
                    raw = fresh.state.body
                else:
                    record = fresh.state.native.member(key).state
                    raw = self.wire._read(physical,record.start,record.size,size)
                    require(sha256(raw).hexdigest()==record.digest,'source_changed','Birth texture bytes changed')
                with open_output(key) as output:
                    _empty_output(source,output)
                    for offset in range(0,len(raw),BLOCK):
                        self.wire.check()
                        _write(output,raw[offset:offset+BLOCK])
                    _closed_output(output,member.size)
        self.validate_config(config)

    def rebuild(self, source, index, replacements, output, config):
        state = self._checked(source,index,config)
        require(state.inherited is not None,'source','Display title export requires the exact stock archive')
        _empty_output(source,output)
        items = dict(mapping(replacements,72))
        edited = items.pop(MEMBER,None)
        if edited is None:
            self.codec.rebuild(source,state.inherited,items,output,BASE_CONFIG)
            return
        _separate(source,edited)
        _separate(output,edited)
        length = _size(edited)
        require(1 <= length <= MAX_PROJECTION,'limit','Birth flowchart caption projection exceeds its limit')
        edited.seek(0)
        raw = edited.read(length)
        source_text = self.text.parse(state.captions,FORMAT_CONFIG)
        translated = self.text.parse(raw,FORMAT_CONFIG)
        changes = {u.key:v.source for u,v in zip(source_text.units,translated.units,strict=True) if u.source!=v.source}
        require(self.text.render(source_text,changes,FORMAT_CONFIG)==raw,'verify','Birth flowchart caption projection changed outside its fields')
        if not changes:
            self.codec.rebuild(source,state.inherited,items,output,BASE_CONFIG)
            return
        with TemporaryFile('w+b') as normalized, TemporaryFile('w+b') as staged:
            self.codec.rebuild(source,state.inherited,items,normalized,BASE_CONFIG)
            size = _rewrite(self.wire,normalized,staged,_size(normalized),{KEYS[key]:text for key,text in changes.items()})
            self.wire._scan(staged,size,copy=output)
