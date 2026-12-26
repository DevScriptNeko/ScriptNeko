# SPDX-License-Identifier: GPL-3.0-only
"""Standalone optional WEE3 UI and music metadata tool. Never executes TJS."""
import argparse
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import sys

if __name__ == '__main__':
    root = Path(__file__).resolve().parents[1]
    sys.path[:0] = [str(root), str(root / 'src')]

from plugins.vn_kirikiri.archive import _size
from plugins.vn_kirikiri.wee3_legacy_iend_archive import LegacyWee3IendXp3, VARIANT as BASE
from scriptneko.sdk import ArchiveMember, FormatError, Invocation
from scriptneko.sdk._scope import invocation_scope
from scriptneko.game_library.paths import open_readonly, validated_local_root


ORIGINAL = '9587c61069ee4eee67791b9a525237e63aa3848da9ea550bd97e21d447bbb8e8'
OVERRIDE = 'main/Override.tjs'
MUSIC = 'main/musiclist.csv'
FILES = {
    OVERRIDE: ('530993040b78b8024614965487b5c2949d4baca82f4530cc0981718d904a5027',
               '30c29c1e1ba02bc8606d290d53f3a50873a9576defb87384d7ef8fe161181a8c'),
    MUSIC: ('708bc2c42714e8c78ba3d8b505d7b16c22505c51e7bea863f9b988c5d17726c5',
            'd58952da5302fb10e1cecada10990cbbdba5ad0ef4c4c6d45f493ed3c0ff2fdd'),
}
LIMIT = 1024**2
CFG = {'variant': 'wee3-optional-ui-and-track-titles-v1'}
MENU_AT = (259,261,262,264,266,269,283,284,286,291,293,300,302,307)
MENU = re.compile(r'\bthis\.(\w+) += new KAGMenuItem\(this, "([^"\\()\r\n]+?) ?\((?:&[A-Z]|F\d)\) *"')
TRACK = re.compile(r'[^,"\r\n]+,([^,"\r\n]+)\r\n')


def require(ok, message='Unexpected WEE3 text structure'):
    if not ok:
        raise FormatError('verification', message)


def _literal(s):
    # Parentheses and key accelerators stay in the immutable template.
    return (type(s) is str and 0 < len(s) <= 120 and s == s.strip()
            and s.isprintable() and not any(ch in s for ch in '"\\()&%$@{}[]\x60;')
            and any(c.isalnum() for c in s))


def _spans(name, text):
    lines = text.splitlines(keepends=True)
    offsets = [0]
    for line in lines:
        offsets.append(offsets[-1]+len(line))
    if name == MUSIC:
        require(len(lines) == 36 and lines[0].startswith('#'))
        for number in range(2, 37):
            match = TRACK.fullmatch(lines[number-1])
            require(match is not None)
            a,b = match.span(1)
            yield f'music.title.{number-1:02d}', offsets[number-1]+a, offsets[number-1]+b
    else:
        require(name == OVERRIDE and len(lines) >= 307)
        for number in MENU_AT:
            line = lines[number-1]
            match = MENU.search(line)
            require(match is not None)
            key = 'menu.en.' + match[1]
            a,b = match.span(2)
            yield key, offsets[number-1]+a, offsets[number-1]+b


def _parse(name, raw):
    require(name in FILES and type(raw) is bytes and 0 < len(raw) <= LIMIT)
    encoding = 'utf-8' if name == MUSIC else 'utf-16-le'
    prefix = b'' if name == MUSIC else b'\xff\xfe'
    require(raw.startswith(prefix))
    try:
        text = raw[len(prefix):].decode(encoding)
    except UnicodeError as exc:
        raise FormatError('encoding','Unreadable WEE3 UI') from exc
    require('\0' not in text)
    spans = tuple(_spans(name, text))
    fields = {}
    masked = text
    for key,a,b in reversed(spans):
        value = text[a:b]
        require(key not in fields and _literal(value))
        if name == MUSIC:
            require(',' not in value)
        fields[key] = value
        masked = masked[:a]+'\0'+masked[b:]
    require(sha256(masked.encode(encoding)).hexdigest() == FILES[name][1],
            'Non-text edits, changed controls or incompatible WEE3 version')
    return text, encoding, prefix, spans, {k:fields[k] for k,_,_ in spans}


def parse(name, raw):
    return _parse(name, raw)[4]


def render(name, raw, edits):
    text, encoding, prefix, spans, fields = _parse(name, raw)
    require(type(edits) is dict and edits.keys() <= fields.keys(), 'Unknown key')
    for key,a,b in reversed(spans):
        if key in edits:
            value = edits[key]
            require(_literal(value) and (name != MUSIC or ',' not in value), 'Unsafe or empty literal')
            text = text[:a]+value+text[b:]
    result = prefix+text.encode(encoding)
    require(parse(name, result) == fields | edits)
    return result


class OptionalArchive(LegacyWee3IendXp3):
    """Keep the original reader's full admission criteria and verified records."""
    codec_id = 'vn_kirikiri:wee3-optional-ui'

    @staticmethod
    def validate_config(config):
        require(config == CFG)

    @staticmethod
    def _projects_member(name):
        return name in FILES or LegacyWee3IendXp3._projects_member(name)

    def _parse(self, source, *, metadata_only=False, variant=CFG['variant'], native=None):
        checked = LegacyWee3IendXp3()._parse(source, metadata_only=metadata_only,
                                              variant=BASE, native=native)
        extra = set()
        members = []
        for ordinal, record in enumerate(checked.records):
            if record.name in FILES:
                require(record.original <= LIMIT)
                extra.add(record.name)
            if self._projects_member(record.name):
                members.append(ArchiveMember(f'member-{ordinal:06d}',record.name,record.original,record))
        require(extra == FILES.keys())
        return replace(checked, variant=variant, members=tuple(members))

    def _guard_other_replacement(self, source, record, stream):
        if record.name not in FILES:
            return super()._guard_other_replacement(source,record,stream)
        length = _size(stream)
        require(0 < length <= LIMIT)
        original = b''.join(self._member_blocks(source,record))
        accepted = b''.join(self._blocks(stream,0,length))
        require(render(record.name,original,parse(record.name,accepted)) == accepted)
        return BytesIO(accepted)


def file_digest(source, original_header=None):
    """Hash output or verify its immutable original extent, restoring the old pointer."""
    source.seek(0)
    h = sha256()
    left = _size(source)
    if original_header is not None:
        require(left >= 1805628836 and source.read(11) == original_header[:11])
        h.update(original_header)
        source.seek(19)
        left = 1805628836-19
    while left:
        block = source.read(min(left,LIMIT))
        require(block)
        h.update(block)
        left -= len(block)
    source.seek(0)
    return h.hexdigest()


def read_catalog(source, *, stock=True):
    codec = OptionalArchive()
    if stock:
        require(_size(source)==1805628836 and file_digest(source)==ORIGINAL,
                'Select the original WEE3 data.xp3')
    idx = codec.inspect(source,CFG)
    bodies, fields = {}, {}
    for member in idx.members:
        if member.name not in FILES:
            continue
        buf = BytesIO()
        codec.read_member(source,idx,member.key,buf,CFG)
        raw = bodies[member.name] = buf.getvalue()
        if stock:
            require(sha256(raw).hexdigest()==FILES[member.name][0])
        fields.update(parse(member.name,raw))
    require(len(fields)==49)
    return codec,idx,bodies,fields


def plan(idx, bodies, fields, edits):
    require(type(edits) is dict and edits.keys() <= fields.keys(), 'Unknown key')
    replacements = {}
    for m in idx.members:
        if m.name in FILES:
            raw = bodies[m.name]
            updates = {k:edits[k] for k in parse(m.name,raw) if k in edits}
            blob = render(m.name,raw,updates)
            if raw != blob:
                replacements[m.key] = BytesIO(blob)
    return replacements


def verify(stream, header, original, changes, expected):
    require(file_digest(stream,header) == ORIGINAL)
    fresh,idx,_,fields = read_catalog(stream,stock=False)
    require(fields == expected)
    for i,(before,after) in enumerate(zip(original.state.records,idx.state.records,strict=True)):
        key = f'member-{i:06d}'
        require(before.name==after.name)
        if key in changes:
            require(b''.join(fresh._member_blocks(stream,after)) == changes[key].getvalue())
        else:
            require(before.raw==after.raw)
    require(len(LegacyWee3IendXp3().inspect(stream,{'variant':BASE}).members)==1728)
    if not changes:
        require(file_digest(stream)==ORIGINAL)


def unique_pairs(items):
    result = dict(items)
    require(len(items)==len(result), 'Duplicate key')
    return result


def cli():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('action',choices=['extract','build'])
    p.add_argument('directory',type=Path,help='WEE3 folder containing original data.xp3')
    p.add_argument('json',type=Path,help='New UTF-8 catalog for extract, edited UTF-8 catalog for build')
    p.add_argument('--output',type=Path,help='New XP3 file outside the game folder for build')
    args = p.parse_args()
    require((args.action=='build') == (args.output is not None))
    game = validated_local_root(args.directory.resolve(strict=True))
    out = args.output if args.output is not None else args.json
    require(out.suffix.lower()==('.xp3' if args.output is not None else '.json'))
    out = out.resolve()
    require(not out.is_relative_to(Path(game)) and not out.exists(), 'Choose a new file outside the game')
    with open_readonly(game,'data.xp3') as src:
        codec,idx,bodies,fields = read_catalog(src)
        if args.action == 'extract':
            with out.open('x',encoding='utf-8') as fp:
                json.dump(fields, fp, indent=2, ensure_ascii=False)
            return
        with args.json.open('rb') as fp:
            payload = fp.read(LIMIT+1)
        require(len(payload)<=LIMIT)
        edits = json.loads(payload.decode('utf-8-sig'),object_pairs_hook=unique_pairs)
        changes = plan(idx,bodies,fields,edits)
        src.seek(0)
        header = src.read(19)
        with out.open('xb') as fp:
            codec.rebuild(src,idx,changes,fp,CFG)
        with out.open('rb') as fp:
            verify(fp,header,idx,changes,fields|edits)
    print('WEE3 archive verified. Runtime visibility has not been tested.')


if __name__ == '__main__':
    with invocation_scope(Invocation(surface='game_asset', readonly=True)):
        cli()
