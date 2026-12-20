# SPDX-License-Identifier: GPL-3.0-only
"""Inert localized events and menu strings in the checked Windows plain language archive."""
from collections.abc import Mapping
from dataclasses import replace
from hashlib import sha256
import re
from scriptneko.sdk import Document, Unit
from .dialogue import Literal, MoonDialogue, Node, Reader, SPEAKER, fail, good_text, message
from .event_labels import LABEL_VARIANT, MoonDialogueCommands, string, walk
from .expanded_zip import SLOTS
from .review_pins import PINS

STORY = 'vn_moon_locale:story-protected-tags'
MENU = 'vn_moon_locale:menu-bios'
VARIANT = 'moon-story-protected-tags-v1'
UI = 'moon-menu-bios-v1'
# Four empty name resets. Also preserve known irregular escape runs, including
# trailing backslashes. Never let a bracket parameter leak into display text.
MARK=re.compile(r'\\(?:(?:nm|name)\[[^\[\]\\\r\n]{0,120}\]|e\[(?:[0-9]{1,8}|aa)\]|(?:c|w|v|oi|p)\[[0-9]{1,8}\]|ignr|inc|i|b|[.!|^<>{}\\]| c\[0\]|mica| |$)')
LABEL = re.compile(r'\\(?:nm|name)\[([^\[\]\\\r\n]{0,120})\]')
# These single-command windows have the same localized label in all ten
# parallel tables. Resolve against an existing spelling in the current slot.
PARALLEL = {
    ('pl',(0,77,24,3,0,15,0)):' John ',
    ('es',(0,123,2,0,0,0,0)):' John ',
    ('es',(0,80,20,1,0,2,1)):' Nicolas ',
}


def windows(root):
    def descend(n,path):
        if n.tag!=ord('['):
            return
        ordinal=-1
        for position,child in enumerate(n.value):
            line=message(child)
            if line is None:
                if child.tag==ord('o') and child.value[0].value==b'RPG::EventCommand' and child.value[1][b'@code'].value in (101,401):
                    fail('variant','Unsupported message shape')
                yield path,None
                yield from descend(child,path+(position,))
                continue
            if line[0]==101:
                ordinal+=1
            yield path+(ordinal,),line
        yield path,None
    for part,key in enumerate((b'map_data_ary',b'ce_data_ary')):
        yield from descend(root.value[1][key],(part,))


def signature(root):
    digest=sha256()
    for path,line in windows(root):
        if line is None:
            continue
        code,indent,_,text,ascii_only=line
        if '\\' in MARK.sub('',text):
            fail('controls','Unrecognized control in a message')
        digest.update(repr((path,code,indent,ascii_only,MARK.findall(text))).encode('utf-8'))
    return digest.hexdigest()


def add(units,literals,cell,text,ascii_only,key,speaker=None,split=False):
    at=0
    intervals=[]
    multiline = not split and '\n' in text
    if split or multiline:
        for mark in (MARK if split else re.compile(r'\r?\n')).finditer(text):
            intervals.append((at,mark.start()))
            at=mark.end()
    intervals.append((at,len(text)))
    ranges=[]
    for ordinal,(a,b) in enumerate(intervals):
        body=text[a:b]
        value=body.strip()
        if not value:
            continue
        if not good_text(value):
            fail('literal','Invalid text in a selected source field')
        begin=a+len(body)-len(body.lstrip())
        start=len(text[:begin].encode('utf-8'))
        label=f'{key}-{ordinal}' if split or multiline else key
        ranges.append((label,start,start+len(value.encode('utf-8'))))
        units.append(Unit(label,value,speaker=speaker,order=len(units)))
    if ranges:
        literals.append(Literal(cell.start,cell.end,cell.value,ascii_only,tuple(ranges)))


class Story(MoonDialogue):
    format_id=STORY

    def validate_config(self,config):
        if (not isinstance(config,Mapping) or config.keys()!={'variant','slot'} or
                config['variant']!=VARIANT or config['slot'] not in SLOTS):
            fail('config','Select one qualified language slot')

    def parse(self,raw,config):
        self.validate_config(config)
        slot=config['slot']
        plain=MoonDialogueCommands().parse(raw,{'variant':LABEL_VARIANT})
        reader=Reader(raw)
        root=reader.node()
        if signature(root)!=PINS[slot]:
            fail('identity','The message controls or event paths changed')
        units,literals=[],[]
        sequence=0
        speaker=prior=None
        seen=set()
        for path,line in windows(root):
            if line is None:
                speaker=prior=None
                continue
            code,indent,cell,text,ascii_only=line
            sequence+=1
            if code==101 or prior!=indent:
                speaker=None
            prior=indent
            names=LABEL.findall(text)
            if len(names)>1 or (names and names[0] and SPEAKER.findall(text)!=names):
                fail('identity','Ambiguous or unsupported nameplate')
            if names:
                speaker=names[0] or None
                if speaker:
                    seen.add(speaker)
            attached=PARALLEL.get((slot,path))
            if attached and (code!=101 or names or speaker or attached not in seen):
                fail('identity','A parallel-source label no longer matches an isolated unnamed window')
            if cell.object_id in reader.referenced:
                fail('reference','Unexpected shared message object')
            add(units,literals,cell,text,ascii_only,f'message-{sequence:06d}',attached or speaker,True)
        for u in plain.units:
            if not u.key.startswith('message-'):
                units.append(replace(u,order=len(units)))
        literals.extend(t for t in plain.state if not t.spans[0][0].startswith('message-'))
        literals.sort(key=lambda t:t.start)
        if any(a.end>b.start for a,b in zip(literals,literals[1:])):
            fail('reference','Overlapping item and story text')
        return Document(STORY,raw,tuple(units),tuple(literals))


class MenuReader(Reader):
    # The biography table is a sparse integer-keyed hash below a symbol-keyed root.
    def node(self,depth=0):
        if self.raw[self.pos:self.pos+1]!=b'{':
            return super().node(depth)
        if depth>1:
            fail('variant','Unexpected nested metadata hash')
        start=self.pos
        self.take(1)
        ref=self.objects
        self.objects+=1
        pairs={}
        for _ in self.collection():
            k=self.node(depth+1)
            if k.tag not in (b'i' if depth else b':;') or k.value in pairs:
                fail('variant','Invalid metadata key')
            pairs[k.value]=self.node(depth+1)
        return Node(ord('{'),(None,pairs),start,self.pos,ref)


class Menu(MoonDialogue):
    format_id=MENU

    def validate_config(self,config):
        if not isinstance(config,Mapping) or dict(config)!={'variant':UI}:
            fail('config','Select ordinary locale menu metadata')

    def parse(self,raw,config):
        self.validate_config(config)
        if type(raw) is not bytes or len(raw)>65536:
            fail('limit','Invalid locale metadata size')
        reader=MenuReader(raw)
        root=reader.node()
        if root.tag!=ord('{') or reader.pos!=len(raw) or reader.referenced:
            fail('variant','Expected a closed locale metadata table')
        rows=root.value[1]
        fields={b'scene_save_title',b'scene_load_title',b'menu_note_text',b'menu_description',
                b'menu_note_sep',b'window_file_autosave',b'window_file_file',b'lang_name_native'}
        arrays={b'scene_end_commands':2,b'menu_commands1':3,b'menu_commands2':3}
        required=fields|arrays.keys()|{b'menu_bio'}
        optional={b'font_menu',b'font_speech',b'fs_menu_tab',b'fs_menu_notes',b'fs_menu_notes_desc',b'fs_menu_bio'}
        if not required<=rows.keys()<=required|optional:
            fail('variant','Unknown menu layout')
        units,literals=[],[]
        for key,node in rows.items():
            label='menu-'+key.decode('ascii').replace('_','-')
            if key in fields:
                add(units,literals,*string(node),label)
            elif key in arrays:
                if node.tag!=ord('[') or len(node.value)!=arrays[key]:
                    fail('variant','Unexpected menu command array')
                for i,item in enumerate(node.value):
                    add(units,literals,*string(item),f'{label}-{i}')
            elif key==b'menu_bio':
                if node.tag!=ord('{') or node.value[1].keys()!={1,2,3,4}:
                    fail('variant','Invalid biography indices')
                for i,item in node.value[1].items():
                    add(units,literals,*string(item),f'{label}-{i}')
        if len(literals)!=20:
            fail('variant','Missing required menu fields')
        return Document(MENU,raw,tuple(units),tuple(literals))
