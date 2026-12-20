# SPDX-License-Identifier: GPL-3.0-only
"""English DR2 Steam 1312489. Text operands only, never relocate LIN or PAK."""
from collections.abc import Mapping
from hashlib import sha256
import re
import struct
from scriptneko.sdk import Document, Unit, FormatError
from plugins.vn_agar import dr2_lins_mirror_wad as mirror, dr2_localization as common
from plugins.vn_agar.dr2_named_lin import NAMEPLATES as KNOWN, FLAG_WIDTHS, flag_end
NAMEPLATES = KNOWN | {18:"Junko Enoshima",20:"Makoto Naegi",21:"Kyoko Kirigiri",23:"Teruteru\u0027s Mom"}
from plugins.vn_agar.dr2_lin import OPERAND_WIDTHS
from plugins.vn_agar.lin_text import Lin2FixedText

LIN = {'variant': 'dr2-steam-1312489-lin-lines'}
PACK = {'variant': 'dr2-steam-1312489-pak-lines'}
# Widths of opaque commands verified from framing, declared counts and
# consecutive text references on this edition. Never infer control flow.
WIDTH = OPERAND_WIDTHS | {7:5, 0x12:2, 0x13:2, 0x16:2, 0x1d:0, 0x24:4,
    0x28:4, 0x29:13, 0x2a:12, 0x30:2, 0x31:0, 0x34:3, 0x35:2, 0x3f:0, 0x48:5}
DISPLAY = frozenset((3,4,6,9,10,11,0x14,0x1f,0x22,0x25))
TOKEN = re.compile(r'<(?:CLT|RUB)(?: [0-9]+)*>|[<>]|\\[nrt]|%[di%]|[\r\n%#\[\]{}$\\@罰◇○山□]')


def need(ok):
    if not ok:
        raise FormatError('layout', 'Unqualified DR2 layout, control change or text length')


def roles(raw, limit, count):
    need(raw[16:18] == b'\x70\x00' and int.from_bytes(raw[18:20],'little') == count)
    i = 16
    row = 0
    actor = None
    sprites, voices, result = [], [], {}
    while i < limit:
        if limit-i <= 3 and not any(raw[i:limit]):
            break
        need(i+2 <= limit and raw[i] == 112)
        op = raw[i+1]
        a = i+2
        if op in FLAG_WIDTHS:
            i = flag_end(raw,a,limit,FLAG_WIDTHS[op])
            need(i is not None)
        else:
            need(op in WIDTH)
            i = a+WIDTH[op]
        need(i <= limit)
        if op in DISPLAY:
            continue
        if op == 0x21:
            actor = raw[a]
            voices.clear()
            sprites.clear()
            continue
        if op == 0x1e:
            sprites.append(raw[a+1])
            continue
        if op == 8:
            voices.append(raw[a])
            continue
        if op == 2:
            need(int.from_bytes(raw[a:i],'big') == row)
            if actor is not None:
                if not sprites or (sprites == [actor] and voices in ([],[actor])):
                    if actor != 255:
                        result[row] = (actor, 'explicit')
            elif len(sprites)==1 and sprites==voices and sprites[0] in NAMEPLATES:
                result[row] = (sprites[0], 'portrait_voice')
            row += 1
        actor = None
        sprites.clear()
        voices.clear()
    need(row == count)
    from .debate_roles import apply
    return apply(raw,limit,count,result)


def line_slots(raw, pack, cancellation=None):
    need(type(raw) is bytes and 12 <= len(raw) <= 4*1024**2)
    if pack:
        base = 0
        count, = struct.unpack_from('<I',raw)
        need(0 < count <= 65535 and count*4+8 <= len(raw))
        names = {}
    else:
        if struct.unpack_from('<3I',raw)==(1,12,len(raw)):
            return
        doc = Lin2FixedText(cancellation).parse(raw,mirror.FIXED)
        base, = struct.unpack_from('<I',raw,8)
        count = doc.state.row_count
        names = roles(raw,base,count)
    offsets = struct.unpack_from(f'<{count}I',raw,base+4)+(len(raw)-base,)
    need(offsets[0]==8+4*count)
    if pack:
        need(struct.unpack_from('<I',raw,4+4*count)[0]==len(raw))
    for j,(a,b) in enumerate(zip(offsets,offsets[1:])):
        need(a+4<=b<=len(raw)-base and a%2==b%2==0)
        data = raw[base+a:base+b]
        need(data.startswith(b'\xff\xfe') and data.endswith(b'\0\0'))
        try:
            text = data[2:].decode('utf-16le').rstrip('\0')
        except UnicodeError as exc:
            raise FormatError('encoding','Invalid DR2 UTF-16') from exc
        need(all(c.isprintable() or c in '\n\u3000' for c in text))
        if not text.strip():
            continue
        value = text.strip('\n')
        pos = base+a+2+2*(len(text)-len(text.lstrip('\n')))
        actor, origin = names.get(j,(None,None))
        label = NAMEPLATES.get(actor)
        if label is None and actor is not None:
            label = str(actor)
        yield j, value, label, (pos, len(value.encode('utf-16le')), origin)


class Lines:
    api_version = 1
    format_id = 'vn_agar_dr2:lines'
    version = '1.0.0'
    settings = LIN
    packed = False

    def __init__(self, cancellation=None):
        self.cancellation = cancellation

    def validate_config(self, config):
        need(isinstance(config,Mapping) and dict(config)==self.settings)

    def parse(self,raw,config):
        self.validate_config(config)
        units, spans = [], []
        for j,text,label,span in line_slots(raw,self.packed,self.cancellation):
            units.append(Unit(f'row-{j:06d}',text,speaker=label,order=len(units)))
            spans.append(span)
        return Document(self.format_id,raw,tuple(units),(sha256(raw).digest(),tuple(spans)))

    def render(self,document,translations,config):
        need(type(document) is Document and isinstance(translations,Mapping))
        base = self.parse(document.raw,config)
        need(base==document and base.state==document.state)
        need(translations.keys() <= {u.key for u in base.units})
        result = bytearray(base.raw)
        for u,(pos,n,_) in zip(base.units,base.state[1],strict=True):
            text = translations.get(u.key,u.source)
            if text == u.source:
                continue
            need(type(text) is str and len(text)<=n//2 and text.strip() and text==text.strip('\n'))
            need(all(c.isprintable() or c in '\n\u3000' for c in text))
            need(TOKEN.findall(u.source)==TOKEN.findall(text))
            data = text.encode('utf-16le')
            need(len(data)==n)
            result[pos:pos+n] = data
        return bytes(result)


class PakLines(Lines):
    format_id = 'vn_agar_dr2:pak-lines'
    settings = PACK
    packed = True


class MirrorCheck(Lines):
    settings = mirror.FIXED


from io import BytesIO
from scriptneko.sdk import ArchiveMember
from plugins.vn_agar.archive import _write, _length, _fail
from . import nested, extra_text

# The final PAK is a two-string table sharing a physical resource with
# seven graphics banks. Mask this tail on the image side to give each
# editable document a stable identity across changes to the other.
TW = ArchiveMember('member-000188','Dr2/data/us/bin/twilight_all.pak',1344384+60)
TEXT = ArchiveMember('twilight-strings','Dr2/data/us/bin/twilight-strings.pak',60)
SPLIT = 1344384


class Mirror(mirror.Dr2MirrorAgar):
    codec_id = 'vn_agar_dr2:lined-wad'
    version = '1.0.0'
    literal_editor = MirrorCheck

    def _visible(self, native, banks):
        visible = super()._visible(native,banks)
        if native.member(TW.key)!=TW or any(m.key==TEXT.key or m.name==TEXT.name for m in visible):
            _fail('layout','Unexpected DR2 Twilight member identity')
        return visible+(TEXT,)

    def _pair(self,source,index,config):
        buf = BytesIO()
        super().read_member(source,index,TW.key,buf,config)
        data = buf.getvalue()
        if (len(data)!=TW.size or struct.unpack_from('<I',data)[0]!=8
                or struct.unpack_from('<I',data,32)[0]!=SPLIT):
            _fail('layout','Unexpected DR2 Twilight directory')
        extra_text.ExtraText().parse(data[SPLIT:],extra_text.config('twilight'))
        return {TW.key:data[:SPLIT]+bytes(60),TEXT.key:data[SPLIT:]}

    def read_member(self,source,index,member_key,output,config):
        if member_key not in (TW.key,TEXT.key):
            return super().read_member(source,index,member_key,output,config)
        if source is output:
            _fail('stream','Expected separate DR2 output')
        _write(output,self._pair(source,index,config)[member_key])

    def read_members(self,source,index,member_keys,open_output,config):
        if (type(member_keys) is not tuple or any(type(k) is not str for k in member_keys)
                or len(set(member_keys))!=len(member_keys) or not callable(open_output)):
            _fail('contract','Invalid DR2 projection batch')
        keys = tuple(k for k in member_keys if k not in (TW.key,TEXT.key))
        if keys==member_keys:
            return super().read_members(source,index,keys,open_output,config)
        pair = self._pair(source,index,config)
        # Handle virtual outputs within the existing physical batch so
        # the same digest guards cover mutations during client callbacks.
        from contextlib import contextmanager
        physical = tuple(k for k in member_keys if k!=TEXT.key)
        if TW.key not in physical:
            physical += (TW.key,)
        position = 0

        def emit(k):
            with open_output(k) as out:
                if out is source:
                    _fail('stream','Expected separate Twilight output')
                _write(out,pair[k])

        @contextmanager
        def factory(key):
            nonlocal position
            if position<len(member_keys) and member_keys[position]==TEXT.key:
                emit(TEXT.key)
                position += 1
            if key!=TW.key:
                with open_output(key) as out:
                    yield out
                position += 1
            else:
                buf = BytesIO()
                yield buf
                if buf.getvalue()!=pair[TW.key][:SPLIT]+pair[TEXT.key]:
                    _fail('conflict','Twilight changed before projection')
                if TW.key in member_keys:
                    emit(TW.key)
                    position += 1
            if position<len(member_keys) and member_keys[position]==TEXT.key:
                emit(TEXT.key)
                position += 1
        super().read_members(source,index,physical,factory,config)
        if position!=len(member_keys):
            _fail('contract','Incomplete DR2 output')

    def rebuild(self,source,index,replacements,output,config):
        if not isinstance(replacements,Mapping) or source is output:
            _fail('stream','Invalid DR2 output or replacements')
        edits = dict(replacements)
        if TW.key in edits or TEXT.key in edits:
            pair = self._pair(source,index,config)
            for key,original in tuple(pair.items()):
                if key not in edits:
                    continue
                stream = edits.pop(key)
                if stream is source or stream is output or _length(stream)!=len(original):
                    _fail('stream','Wrong Twilight replacement stream or size')
                data = self._read(stream,0,len(original))
                if key==TW.key:
                    if data[:36]!=original[:36] or data[SPLIT:]!=bytes(60) or nested.slots(data)!=nested.slots(original):
                        _fail('layout','Invalid Twilight image replacement')
                else:
                    table = extra_text.ExtraText()
                    cfg = extra_text.config('twilight')
                    doc = table.parse(original,cfg)
                    values = {u.key:u.source for u in table.parse(data,cfg).units}
                    if table.render(doc,values,cfg)!=data:
                        _fail('layout','Invalid Twilight text replacement')
                pair[key] = data
            edits[TW.key] = BytesIO(pair[TW.key][:SPLIT]+pair[TEXT.key])
        return super().rebuild(source,index,edits,output,config)


UI = {'variant':'steam-dr2-1312489-english-table'}
ICNS = {'variant':'steam-dr2-1312489-icon-family'}


from plugins.vn_agar import dr_menu_icons as common_views


class Menu(common_views.Menu):
    format_id = 'vn_agar_dr2:menu'
    settings = UI


class Icons(common_views.Icons):
    codec_id = 'vn_agar_dr2:icns'
    settings = ICNS


def setup(context):
    context.register_format(Lines())
    context.register_format(PakLines())
    context.register_format(Menu())
    context.register_image_codec(Icons())
    context.register_image_codec(nested.DeepImages())
    context.register_format(extra_text.ExtraText())
    context.register_archive_codec(Mirror())
