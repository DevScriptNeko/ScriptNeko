# SPDX-License-Identifier: GPL-3.0-only
"""Localize numbered and special flowchart captions while retaining stock identity fields."""

from dataclasses import dataclass
import json
from struct import pack_into
from tempfile import TemporaryFile

from scriptneko.sdk import ArchiveIndex, ArchiveMember, Document, Unit

from . import birth_dual_title_codec as previous
from .birth_code import CONTROL, strg, value
from .birth_control_title_sites import EXTRA_DISPLAY_SITES, LETTERS_SLOTS
from .birth_extended_ui_codec import letter_predicates, letters, number_sha, numbers
from .birth_flowchart_comparison_sites import TITLE_SLOTS
from .birth_flowchart_identity import OPERANDS, UPPER, matrix_signature
from .birth_format import fail, projection, text_body
from .prefix_archive import _empty_output, _separate, _size, _write, configuration
from .prefix_wire import mapping, require


FORMAT = 'vn_gamemaker_txtr:birth-flowchart-family-display-titles'
ARCHIVE = 'vn_gamemaker_txtr:form-birth-flowchart-family-title-split'
VARIANT = 'form-gamemaker17-birth-flowchart-family-title-split-v1'
CONFIG = {'variant': VARIANT}
SITES = previous.DISPLAY_SITES | EXTRA_DISPLAY_SITES
KEYS = {f'flowchart-{slot:05d}':slot for slot in sorted(SITES)}
HOVER, ORACLE = 408, 111
HOVER_OPERANDS = (119022920,119023324)
LETTERS_OPERAND = 119007760


class BirthFlowchartFamilyTitles:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'

    def validate_config(self, config):
        if dict(config)!=CONFIG:
            fail('config','Select the verified Birth flowchart title-family projection')

    def parse(self, raw, config):
        self.validate_config(config)
        if type(raw) is not bytes or not 1<=len(raw)<=previous.MAX_PROJECTION:
            fail('limit','Birth flowchart labels exceed their text projection limit')
        try:
            fields = json.loads(raw.decode('utf-8'))
            if (type(fields) is not dict or tuple(fields)!=tuple(KEYS)
                    or not all(type(text) is str and text_body(text) for text in fields.values())
                    or previous.encode(fields)!=raw):
                fail('layout','Birth flowchart label structure differs')
        except (UnicodeError, RecursionError, json.JSONDecodeError):
            fail('encoding','Birth flowchart label text is malformed')
        return Document(FORMAT,raw,tuple(Unit(key,text,order=i) for i,(key,text) in enumerate(fields.items())),None)

    def render(self, document, replacements, config):
        source = self.parse(document.raw,config)
        if source!=document or set(replacements)-KEYS.keys():
            fail('snapshot','Birth flowchart label snapshot differs')
        result = {unit.key:unit.source for unit in source.units}
        for key,text in replacements.items():
            try:
                encoded = text.encode('utf-8') if type(text) is str else b''
            except UnicodeError:
                fail('encoding','Birth flowchart labels must be valid UTF-8')
            if (not 1<=len(encoded)<=512 or not text_body(text) or '||' in text or CONTROL.search(text)):
                fail('literal','Birth flowchart labels must be bounded plain text')
            if numbers(text)!=numbers(result[key]):
                fail('control','Birth flowchart labels must preserve their original number sequence')
            result[key] = text
        encoded = previous.encode(result)
        self.parse(encoded,config)
        return encoded


@dataclass(frozen=True)
class TitleScope:
    values: tuple
    operands: dict


def joined_scope(stock, edits):
    require(edits.keys()<=SITES.keys(),'layout','Unknown native display-label slot')
    before = {i:stock[i] for i in OPERANDS|set(TITLE_SLOTS)|{ORACLE}}
    choices = tuple(sorted(edits))
    view = {slot:len(stock)+i for i,slot in enumerate(choices)}
    extra = list(edits[slot] for slot in choices)
    after = before|{view[slot]:edits[slot] for slot in choices}
    mapped_title_ids = tuple(view.get(slot,slot) for slot in TITLE_SLOTS)
    operand = {SITES[slot]:(slot,view[slot]) for slot in choices}
    if HOVER in view:
        upper = edits[HOVER].translate(UPPER)
        after[HOVER] = upper
        label = len(stock)+len(extra)
        extra.append(upper)
        operand.update({at:(HOVER,label) for at in HOVER_OPERANDS})
    family = {letters(edits.get(slot,stock[slot])) for slot in LETTERS_SLOTS}
    require(len(family)==1,'control','Translate the numbered flowchart title family with a shared letter prefix')
    sentinel, = family
    if sentinel!=before[ORACLE]:
        require(bool(sentinel),'control','The numbered flowchart title family needs a common ASCII letter prefix')
        after[ORACLE] = sentinel
        operand[LETTERS_OPERAND] = (ORACLE,len(stock)+len(extra))
        extra.append(sentinel)
    require(matrix_signature(before,TITLE_SLOTS)==matrix_signature(after,mapped_title_ids)
        and letter_predicates(before,TITLE_SLOTS,ORACLE)==letter_predicates(after,mapped_title_ids,ORACLE)
        and number_sha(before,TITLE_SLOTS)==number_sha(after,mapped_title_ids),
        'control','A translated flowchart label changes a native comparison or number')
    return TitleScope(stock+tuple(extra),operand)


def native_export(wire,source,output,size,edits):
    stock = wire._parse(source,size,wire._scan(source,size))
    require(tuple(c[0] for c in stock.state.chunks[-3:])==('STRG','TXTR','AUDO'),'layout','Unexpected final native chunks')
    _,_,base,old_end = stock.state.chunks[-3]
    raw = wire._read(source,base,old_end-base,size)
    table = strg(raw,base)
    scope = joined_scope(tuple(text for _,_,text in table),edits)
    packed,pointers = previous.canonical_table(base,scope.values)
    delta = len(packed)-len(raw)
    require(0<len(packed)<=2*1024**2 and abs(delta)<2*1024**2 and delta%128==0,
        'layout','Flowchart family expansion exceeds its native bound')
    moves = {base+row[0]+4:pointers[i] for i,row in enumerate(table)}
    source.seek(0)
    prefix = bytearray(source.read(base))
    require(len(prefix)==base,'stream','Native metadata prefix is truncated')
    for at,address in previous.REFERENCE_CELLS:
        require(value(prefix,at)==address and address in moves,'layout','A typed stock string reference differs')
        pack_into('<I',prefix,at,moves[address])
    for at,(old,new) in scope.operands.items():
        require(value(prefix,at)==old and value(prefix,at-4)==0xc0060000,'layout','A native flowchart operand differs')
        pack_into('<I',prefix,at,new)
    pack_into('<I',prefix,4,size+delta-8)
    pack_into('<I',prefix,base-4,len(packed))
    tail = previous._tail_offsets(source,stock,delta)
    _write(output,prefix)
    _write(output,packed)
    source.seek(old_end)
    for position in range(old_end,size,previous.BLOCK):
        wire.check()
        count = min(previous.BLOCK,size-position)
        block = bytearray(source.read(count))
        require(len(block)==count,'stream','Native media suffix is truncated')
        for at,address in tail.items():
            if position<=at<position+count:
                pack_into('<I',block,at-position,address)
        _write(output,block)
    return size+delta


class BirthFlowchartFamilyArchive(previous.BirthFlowchartDisplayArchive):
    codec_id = ARCHIVE

    def __init__(self, checkpoint=lambda:None):
        super().__init__(checkpoint)
        self.text = BirthFlowchartFamilyTitles()

    def validate_config(self, config):
        configuration(config,VARIANT)

    def _index(self, physical, size, digest):
        native = self.wire._parse(physical,size,digest)
        sections = {key:(start,end) for key,_,start,end in native.state.chunks}
        base,stop = sections['STRG']
        table_raw = self.wire._read(physical,base,stop-base,size)
        table = strg(table_raw,base)
        stock_count = len(previous.STRING_EXTENTS)-1
        require(stock_count<=len(table)<=stock_count+len(SITES)+2,'layout','Flowchart family exceeds its native string count')
        strings = tuple(text for _,_,text in table)
        stock = strings[:stock_count]
        inherited = None
        changes = {}
        if len(table)==stock_count:
            original,body = self.codec.inspect_private(physical,size,digest)
            if digest==previous.STOCK_SHA256:
                inherited = original
        else:
            expected,pointers = previous.canonical_table(base,strings)
            require(expected==table_raw,'layout','Flowchart family string addresses are not canonical')
            physical.seek(0)
            prefix = physical.read(base)
            for slot,position in SITES.items():
                identity = value(prefix,position)
                if identity!=slot:
                    require(stock_count<=identity<len(strings),'layout','A flowchart caption has an invalid native ID')
                    changes[slot] = strings[identity]
            scope = joined_scope(stock,changes)
            require(scope.values==strings,'layout','Flowchart title and control aliases differ from their native IDs')
            require(all(value(prefix,at)==new for at,(_,new) in scope.operands.items()),
                'layout','A flowchart title control is bound to another string')
            code,code_stop = sections['CODE']
            func,func_stop = sections['FUNC']
            logical_code = bytearray(prefix[code:code_stop])
            logical_functions = bytearray(prefix[func:func_stop])
            old_ref = {base+4+start:i for i,start in enumerate(previous.STRING_EXTENTS[:-1])}
            for at,address in previous.REFERENCE_CELLS:
                require(address in old_ref and value(prefix,at)==pointers[old_ref[address]],
                    'layout','A typed native string reference changed logical identity')
                if code<=at<code_stop:
                    pack_into('<I',logical_code,at-code,address)
                elif func<=at<func_stop:
                    pack_into('<I',logical_functions,at-func,address)
            for at,(old,_) in scope.operands.items():
                pack_into('<I',logical_code,at-code,old)
            logical = previous._fixed_projection(base,stock)
            body = projection(base,self.codec.qualify_text(logical,base,bytes(logical_code),code,bytes(logical_functions)),logical)
        captions = previous.encode({key:changes.get(slot,stock[slot]) for key,slot in KEYS.items()})
        self.text.parse(captions,CONFIG)
        self.codec.text.parse(body,previous.BODY_CONFIG)
        members = native.members+(ArchiveMember(previous.BODY,previous.BODY_NAME,len(body)),
            ArchiveMember(previous.MEMBER,previous.NAME,len(captions)))
        return ArchiveIndex(ARCHIVE,members,previous.State(native,inherited,body,captions))

    def rebuild(self, source, index, replacements, output, config):
        state = self._checked(source,index,config)
        require(state.inherited is not None,'source','Birth flowchart family export requires its exact stock archive')
        _empty_output(source,output)
        inherited = dict(mapping(replacements,72))
        captions = inherited.pop(previous.MEMBER,None)
        changes = {}
        if captions is not None:
            _separate(source,captions)
            _separate(output,captions)
            length = _size(captions)
            require(1<=length<=previous.MAX_PROJECTION,'limit','Birth flowchart labels exceed their text projection limit')
            captions.seek(0)
            raw = captions.read(length)
            before,after = (self.text.parse(data,CONFIG) for data in (state.captions,raw))
            requested = {a.key:b.source for a,b in zip(before.units,after.units,strict=True) if a.source!=b.source}
            require(self.text.render(before,requested,CONFIG)==raw,'verify','Birth flowchart labels changed outside their fields')
            changes = {KEYS[key]:text for key,text in requested.items()}
        if not changes:
            self.codec.rebuild(source,state.inherited,inherited,output,previous.BASE_CONFIG)
            return
        with TemporaryFile('w+b') as normalized,TemporaryFile('w+b') as staged:
            self.codec.rebuild(source,state.inherited,inherited,normalized,previous.BASE_CONFIG)
            size = native_export(self.wire,normalized,staged,_size(normalized),changes)
            digest = self.wire._scan(staged,size)
            fresh = self._index(staged,size,digest)
            require(fresh.state.captions==raw,'verify','Birth flowchart captions did not reopen')
            self.wire._scan(staged,size,copy=output)
