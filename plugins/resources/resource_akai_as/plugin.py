# SPDX-License-Identifier: GPL-3.0-only
"""Inert English UTF-8 message bodies in Success HD text scenarios."""
from collections.abc import Mapping
import re
from scriptneko.sdk import Document, Unit, FormatError, SingleFileArchiveCodec

CONFIG = {"variant": "success-hd-english-v1"}
ARGS = {
    "WIN_MES_V":4, "WIN_MES_N":1, "WIN_MES_VX":4, "WIN_MES_TNV":3,
    **{"WIN_MES_V"+s:3 for s in ("FL","FLC","FC","FRC","FR","RL","RLC","RC","RRC","RR","CC")}
}
NO_NAME = {"WIN_MES","WIN_MES_X","WIN_MES_TNLV","Win_Mes3","Log_MesAdd","Log_SubStrAdd","WIN_SELECT"}
BLOCK = re.compile(r'^([A-Za-z0-9_]+)\(([^()\n\r]{0,255})\)\{[ \t\u3000]*\r?\n([^{}]{0,8192}?)^\}',re.M)
MARKER = re.compile(r'#c(?:00|31)')


def require(ok):
    if not ok:
        raise FormatError("format", "Unsupported English text block or modified script boundary")


class Messages:
    api_version = 1
    format_id = "resource_akai_as:messages"
    version = "1.0.0"

    def validate_config(self, config):
        require(isinstance(config, Mapping) and dict(config)==CONFIG)

    def fields(self, tag, args):
        if tag in ARGS:
            parts = args.split(',')
            if len(parts) == ARGS[tag]:
                actor = parts[0].strip()
                if actor and actor.strip('―?？- '):
                    return True, actor
            return True, None
        return tag in NO_NAME, None

    def blocks(self, text):
        for number, match in enumerate(BLOCK.finditer(text), 1):
            tag, args, block = match.groups()
            accepted, speaker = self.fields(tag, args)
            if accepted:
                yield match.start(3), f"{tag}-{number:05d}", tag, speaker, block

    def check_tokens(self, old, new):
        require(re.findall(r'<[^>]*>', new) == re.findall(r'<[^>]*>', old))

    def parse(self,raw,config):
        self.validate_config(config)
        require(type(raw) is bytes and len(raw)<=2**20)
        try:
            text=raw.decode('utf-8')
        except UnicodeError as exc:
            raise FormatError("encoding","Expected UTF-8 scenario") from exc
        require('\x00' not in text and '/*' not in text)
        units=[]
        spans=[]
        for body_start, prefix, tag, speaker, block in self.blocks(text):
            if tag=="WIN_SELECT":
                pieces=[(m.start(),m.group()) for m in re.finditer(r'[^\r\n]+',block)]
            else:
                pieces=[(0,block)]
            for index,(pos,value) in enumerate(pieces):
                start=body_start+pos+len(value)-len(value.lstrip())
                value=value.strip()
                if not value:
                    continue
                require('#' not in MARKER.sub('',value) and '//' not in value)
                newline='\r\n' if '\r\n' in value else '\n'
                require('\r' not in value.replace(newline,'') and '\n' not in value.replace(newline,''))
                key=f"{prefix}-{index}"
                units.append(Unit(key,value.replace(newline,'\n'),speaker=speaker,order=len(units)))
                spans.append((start,start+len(value),newline))
                require(len(units)<=10000)
        return Document(self.format_id,raw,tuple(units),tuple(spans))

    def render(self,document,translations,config):
        require(type(document) is Document and isinstance(translations,Mapping))
        base=self.parse(document.raw,config)
        require(base==document and set(translations)<={u.key for u in base.units})
        raw=base.raw.decode('utf-8')
        chunks=[]
        cursor=0
        expected=[]
        for unit,(start,end,nl) in zip(base.units,base.state,strict=True):
            new=translations.get(unit.key,unit.source)
            require(type(new) is str and 0<len(new)<=4096)
            if new!=unit.source:
                require(new==new.strip() and new.count('\n')==unit.source.count('\n'))
                require(MARKER.findall(new)==MARKER.findall(unit.source) and '#' not in MARKER.sub('',new))
                require(not any(token in new for token in ('{','}','//','/*','*/','\ufeff')))
                require(all(c.isprintable() or c in '\n\u3000' for c in new))
                require(all(part.strip() for part in new.split('\n')))
                self.check_tokens(unit.source, new)
            chunks.extend([raw[cursor:start],new.replace('\n',nl)])
            cursor=end
            expected.append((unit.key,new,unit.speaker))
        output=(''.join(chunks)+raw[cursor:]).encode('utf-8')
        require([(u.key,u.source,u.speaker) for u in self.parse(output,config).units]==expected)
        return output


# Only these installed spellings are permitted. These are native header fields,
# never changes to the script. The first field is also present in intact EN
# calls. The JP files confirm the argument positions for these voice cues.
REVIEWED = {'variant': 'success-hd-english-reviewed-v1'}
SPELLINGS = {
    ('WIN_ES_V', 'Momoko, 2, PAN_C, V07_0447'),
    ('WIN_ME1S_V', 'Kaya, -1, PAN_C, V04_0393'),
}
NO_COMMA = re.compile(
    r'(One-eyedOnmyouji) (?:0, PAN_C, (?:V05_00(?:14|16|17|19|21|22)|null)'
    r'|1, PAN_C, (?:V05_00(?:15|18|20)|null))'
)
BROKEN_PAREN = re.compile(
    r"^WIN_MES_V(?:\(\((OnikiriLeader), -1, PAN_C, V03_0857"
    r"|(Kohaku'sUncle), -1, PAN_C, V22_0008A)\)\{[ \t\u3000]*\r?\n([^{}]{0,8192}?)^\}", re.M
)


class ReviewedMessages(Messages):
    format_id = 'resource_akai_as:reviewed-messages'

    def validate_config(self, config):
        require(isinstance(config, Mapping) and dict(config) == REVIEWED)

    def blocks(self, text):
        # Keep prior keys stable even when an extra native body appears earlier.
        from heapq import merge

        extra = ((m.start(3), f'WIN_MES_V-extra-{i:05d}', 'WIN_MES_V', m[1] or m[2], m[3])
                 for i, m in enumerate(BROKEN_PAREN.finditer(text), 1))
        return merge(super().blocks(text), extra, key=lambda row: row[0])

    def fields(self, tag, args):
        if (tag, args) in SPELLINGS:
            return True, args.split(',', 1)[0]
        if tag == 'WIN_MES_V' and (field := NO_COMMA.fullmatch(args)):
            return True, field[1]
        return super().fields(tag, args)

    def check_tokens(self, old, new):
        # English letters include complete prose between angle delimiters,
        # sometimes continued across blocks. Keep delimiters and arrows.
        require(re.findall(r'[<>↓]', old) == re.findall(r'[<>↓]', new))


def setup(context):
    context.register_format(Messages())
    context.register_format(ReviewedMessages())
    context.register_archive_codec(SingleFileArchiveCodec('resource_akai_as:loose',version='1.0.0'))

