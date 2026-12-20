# SPDX-License-Identifier: GPL-3.0-only
"""Pinned English MDB1 LZ4 archives containing plain EXPA/CHNK tables."""
from collections.abc import Mapping
from hashlib import sha256
from struct import unpack_from, pack, pack_into
import json
import os
import re
from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError, Document, Unit, FormatError

ARCHIVE = 'vn_hundred_line:mdb1-english'
TEXT = 'vn_hundred_line:expa-english'
NAMES = b'mbe text\\char_name'
BATCH = 384
MIB = 1024**2
INDEXES = {'app_romA_text01.dx11.mvgl': 'af8c3b14e73ced8505ce586a653beea41f6f479cb3fde70c9b6596ccb1264f20',
 'app_steam_text01.dx11.mvgl': '35f9b4a8f2dc90358f9c3021dd30b7d8c5813d82cb0ff790edff58d4e707b1c4',
 'app_text01.dx11.mvgl': '66d633cf62d78010aa9e679162d3b30d090be5be0c46d90203a2179b76a399c9',
 'patch_steam_text01.dx11.mvgl': '465079c9368758198dd83ae7eb5c988be4dd78d745b65a22471902e5c13d43cb',
 'patch_text01.dx11.mvgl': '113fd87c192624a9d4c9a90d156ed64cf9fbafe78d98921cddea3ad8e0fc786c'}
ROSTERS = {'app_romA_text01.dx11.mvgl': '44136fa355b3678a1146ad16f7e8649e94fb4fc21fe77e8310c060f61caaff8a',
 'app_steam_text01.dx11.mvgl': '44136fa355b3678a1146ad16f7e8649e94fb4fc21fe77e8310c060f61caaff8a',
 'app_text01.dx11.mvgl': '5385137aee19ba90670d0c63219ef7a948e2674760261d333ba2bda1b1f39647',
 'patch_steam_text01.dx11.mvgl': '44136fa355b3678a1146ad16f7e8649e94fb4fc21fe77e8310c060f61caaff8a',
 'patch_text01.dx11.mvgl': '5a82419543bd328be024705d450f91233482c796e24d1a228dfcd67fcbc627cd'}
CONTROLS = re.compile(r'\[(?:[a-z][a-z0-9_]*|%s[0-9]+)\]|\{(?:fc|image|is|fs|ft|fa|fr|fn|[A-Za-z]+)(?:\([^{}\r\n]{0,192}\)|[0-9]+)?|[{}]|%[-+0-9.]*[a-zA-Z]?|\\[\s\S]?|\r\n|[\r\n]')


def check(ok):
    if not ok:
        raise FormatError('identity', 'Unknown or damaged Hundred Line table or control sequence')


def number(data, pos):
    check(0 <= pos <= len(data)-4)
    return unpack_from('<I', data, pos)[0]


def take(data, pos, cap):
    size = number(data, pos)
    start = pos+4
    check(0 < size <= cap and start+size <= len(data))
    return data[start:start+size], start+size


def block(raw):
    return pack('<I', len(raw))+raw


def inspect_sheet(raw):
    check(raw[:4] == b'EXPA' and number(raw,4) in (1,2))
    p = 8
    for sheet in range(number(raw,4)):
        name,p = take(raw,p,256)
        count = number(raw,p)
        check(count in (2,7,9,12) and p+12+count*4 <= len(raw))
        types = unpack_from('<%dI'%count,raw,p+4)
        width,rows = unpack_from('<II',raw,p+4+count*4)
        p = (p+12+count*4+7)&~7
        check(rows <= 12000 and p+width*rows <= len(raw))
        if not sheet:
            check((types,width) in (((2,7,7,7,7,7,7),56), ((8,7,7,7,7,7,7),56),
                                    ((2,2,7,8,7,7,7,7,7),64), ((2,2,7,8,7,7,7,7,7,7,7,7),88)))
            start,stop,stride = p,p+width*rows,width
        else:
            check(name.rstrip(b'\0') == b'Format' and width in (16,56))
        p += width*rows
    check(raw[p:p+4] == b'CHNK')
    total = number(raw,p+4)
    check(total <= 80000)
    p += 8
    head = raw[:p]
    entries = {}
    for _ in range(total):
        ptr = number(raw,p)
        value,p = take(raw,p+4,262144)
        check(start <= ptr < len(head)-8 and ptr not in entries and len(value)%4 == 0)
        data = value.rstrip(b'\0')
        check(2 <= len(value)-len(data) <= 5 and b'\0' not in data)
        try:
            entries[ptr] = data.decode('utf8')
        except UnicodeError as error:
            raise FormatError('encoding','Invalid EXPA UTF-8') from error
    check(p == len(raw))
    return head,start,stop,stride,entries


def label_table(raw):
    if not raw:
        return {}
    head,start,stop,stride,fields = inspect_sheet(raw)
    check(stride == 56)
    actors = {number(head,i):fields.get(i+8,'') for i in range(start,stop,stride)}
    check(len(actors)==(stop-start)//stride and len(actors) in (496,497))
    return actors


def encode(head, fields):
    parts = [head]
    for ptr,text in fields.items():
        raw = text.encode('utf8')
        length = (len(raw)+5)&~3
        parts.extend((pack('<II',ptr,length),raw,bytes(length-len(raw))))
    return b''.join(parts)


def edit(raw, title, labels, changes, units, accepted):
    head,start,stop,width,fields = inspect_sheet(raw)
    check(title.startswith(b'mbe message\\') == (width in (64,88)))
    prefix = title[4:].decode('ascii').replace('\\','/')
    updates = {}
    for row,i in enumerate(range(start,stop,width)):
        text = fields.get(i+8,'')
        if width == 88:
            check(text == fields.get(i+24,''))
        if not text.strip() or (title==NAMES and not text.strip('?？ \t')):
            continue
        actor = None
        if width != 56:
            role = number(head,i+4)
            check(role in labels)
            value = labels[role]
            if value.strip() and value.strip('?？ \t') and len(value)<=128 and value.isprintable():
                actor = value
        key = prefix+'#'+str(row)
        if units is not None:
            check(len(units)<100000)
            units.append(Unit(key,text,speaker=actor,order=len(units)))
        if key in changes:
            accepted.add(key)
            target = changes[key]
            check(type(target) is str and target.strip() and len(target)<=60000 and '\0' not in target)
            check(CONTROLS.findall(target)==CONTROLS.findall(text))
            if title==NAMES:
                check(target.isprintable() and len(target)<=128 and bool(text.strip('?？ \t'))==bool(target.strip('?？ \t')))
            if target != text:
                updates[i+8] = target
                if width == 88:
                    updates[i+24] = target
    if not updates:
        return raw
    fields.update(updates)
    required=len(head)+sum(8+((len(v.encode('utf8'))+5)&~3) for v in fields.values())
    check(required<=4*MIB)
    return encode(head,fields)


def project(data, changes=None):
    check(type(data) is bytes and 16<=len(data)<=64*MIB and data[:4]==b'THL1')
    count,aux = number(data,4),number(data,8)
    check(1<=count<=BATCH and aux<=MIB and 12+aux<len(data))
    pos=12+aux
    roster=data[12:pos]
    check(sha256(roster).hexdigest() in ROSTERS.values())
    labels={int(k):v for k,v in json.loads(roster).items()}
    header=data[:pos]
    items=[]
    for _ in range(count):
        name,pos=take(data,pos,128)
        check(re.fullmatch(rb'mbe (?:text|message)\\[A-Za-z0-9_.\\-]+',name))
        raw,pos=take(data,pos,4*MIB)
        items.append((name,raw))
    check(pos==len(data))
    units=[] if changes is None else None
    targets={} if changes is None else changes
    accepted=set()
    out=[header]
    output_budget=len(header)
    for name,raw in items:
        new=edit(raw,name,labels,targets,units,accepted)
        if changes is not None:
            output_budget+=8+len(name)+len(new)
            check(output_budget<=64*MIB)
            out.extend((block(name),block(new)))
    check(accepted==targets.keys())
    if changes is None:
        check(0<len(units)<=100000 and len({u.key for u in units})==len(units))
        return tuple(units),items
    check(sum(map(len,out))<=64*MIB)
    return b''.join(out)


class English:
    api_version,version,format_id=1,'1.0.0',TEXT

    def validate_config(self, config):
        if not isinstance(config,Mapping) or dict(config)!={'variant':'english-v1'}:
            raise FormatError('config','Select the exact English EXPA profile')

    def parse(self,raw,config):
        self.validate_config(config)
        return Document(TEXT,raw,project(raw)[0],None)

    def render(self,document,translations,config):
        check(isinstance(translations,Mapping) and self.parse(document.raw,config)==document)
        return project(document.raw,dict(translations))


def asset(ok):
    if not ok:
        raise GameAssetError('identity','Hundred Line archive bounds or identity mismatch')


def read(stream, cap):
    stream.seek(0,2)
    left=stream.tell()
    asset(0<left<=cap)
    stream.seek(0)
    chunks=[]
    while left:
        b=stream.read(min(left,65536))
        asset(type(b) is bytes and 0<len(b)<=left)
        chunks.append(b)
        left-=len(b)
    return b''.join(chunks)


def emit(output,data):
    for pos in range(0,len(data),65536):
        part=data[pos:pos+65536]
        asset(output.write(part)==len(part))


def different(a,b):
    if a is b:
        return False
    try:
        x,y=os.fstat(a.fileno()),os.fstat(b.fileno())
    except (AttributeError,OSError,ValueError):
        return True
    return (x.st_dev,x.st_ino)!=(y.st_dev,y.st_ino)


def unpack(data,row):
    import lz4.block
    _,a,z,w=row
    try:
        result=lz4.block.decompress(data[a:a+w],uncompressed_size=z)
    except (ValueError,lz4.block.LZ4BlockError) as error:
        raise GameAssetError('compression','Invalid LZ4 block') from error
    asset(len(result)==z and result[:4]==b'EXPA')
    return result


def view(data, tag, aux):
    asset(32<=len(data)<=96*MIB)
    magic,n,slots,total,start,size=unpack_from('<4sIIIQQ',data)
    base=32+n*16
    directory=base+128*n
    asset(magic==b'MDB1' and n==slots==total+1 and 2<=n<=11000)
    asset(directory+24*total==start and start<size==len(data))
    digest=sha256(data[:24]+data[32:directory]).hexdigest()
    asset(INDEXES[tag]==digest)
    titles=[None]*total
    for i in range(1,n):
        order=unpack_from('<I',data,32+16*i+4)[0]
        asset(order<total and titles[order] is None)
        titles[order]=data[base+i*128:base+(i+1)*128].split(b'\0')[0]
    rows=[]
    offset=start
    expanded=0
    for i,title in enumerate(titles):
        pos,z,w=unpack_from('<QQQ',data,directory+i*24)
        asset(pos+start==offset and 0<z<=4*MIB and 0<w<=5*MIB and offset+w<=size)
        expanded+=z
        asset(expanded<=128*MIB)
        rows.append((title,offset,z,w))
        offset+=w
    asset(offset==size)
    chunks={}
    for i in range(0,total,BATCH):
        batch=rows[i:i+BATCH]
        key='part-%04d'%(i//BATCH)
        length=12+len(aux)+sum(8+len(name)+z for name,_,z,_ in batch)
        asset(length<=64*MIB)
        chunks[key]=(i,length)
    return rows,aux,chunks,directory


def fragment(data,rows,aux,i):
    group=rows[i:i+BATCH]
    parts=[pack('<4sII',b'THL1',len(group),len(aux)),aux]
    for row in group:
        parts.extend((block(row[0]),block(unpack(data,row))))
    return b''.join(parts)


class Archive:
    api_version,version,codec_id,can_write=1,'1.0.0',ARCHIVE,True

    def validate_config(self,config):
        if (not isinstance(config,Mapping) or set(config)!={'archive','roles'}
                or type(config['archive']) is not str or config['archive'] not in INDEXES
                or type(config['roles']) is not str or not config['roles'].isascii() or len(config['roles'])>8192
                or sha256(config['roles'].encode()).hexdigest()!=ROSTERS[config['archive']]):
            raise GameAssetError('config','Select a verified English MDB1 archive')

    def snapshot(self,source,config):
        self.validate_config(config)
        data=read(source,96*MIB)
        rows,aux,chunks,directory=view(data,config['archive'],config['roles'].encode('ascii'))
        members=tuple(ArchiveMember(k,k+'.thl',length) for k,(i,length) in chunks.items())
        return ArchiveIndex(ARCHIVE,members,sha256(data).digest()),data,rows,aux,chunks,directory

    def inspect(self,source,config):
        return self.snapshot(source,config)[0]

    def read_member(self,source,index,member_key,output,config):
        asset(different(source,output))
        fresh,data,rows,aux,chunks,_=self.snapshot(source,config)
        asset(index==fresh and index.state==fresh.state and member_key in chunks)
        emit(output,fragment(data,rows,aux,chunks[member_key][0]))

    def rebuild(self,source,index,replacements,output,config):
        import lz4.block
        asset(different(source,output) and isinstance(replacements,Mapping))
        fresh,data,rows,aux,chunks,directory=self.snapshot(source,config)
        asset(index==fresh and index.state==fresh.state)
        changes={}
        for key,stream in dict(replacements).items():
            asset(key in chunks and different(stream,source) and different(stream,output))
            i=chunks[key][0]
            before=fragment(data,rows,aux,i)
            after=read(stream,64*MIB)
            if before==after:
                continue
            try:
                prior,parts=project(before)
                updated,newparts=project(after)
                asset([u.key for u in prior]==[u.key for u in updated])
                edits={u.key:v.source for u,v in zip(prior,updated) if u.source!=v.source}
                asset(project(before,edits)==after)
            except FormatError as error:
                raise GameAssetError('translation','Invalid or altered EXPA table') from error
            for j,((_,old),(_,new)) in enumerate(zip(parts,newparts)):
                if old!=new:
                    asset(len(new)<=4*MIB)
                    changes[i+j]=(len(new),lz4.block.compress(new,store_size=False))
        if not changes:
            emit(output,data)
            return
        start=rows[0][1]
        head=bytearray(data[:start])
        payload=bytearray()
        for i,(_,a,z,w) in enumerate(rows):
            z,body=changes.get(i,(z,data[a:a+w]))
            pack_into('<QQQ',head,directory+24*i,len(payload),z,len(body))
            payload.extend(body)
            asset(start+len(payload)<=96*MIB)
        pack_into('<Q',head,24,start+len(payload))
        result=bytes(head+payload)
        view(result,config['archive'],aux)
        emit(output,result)


def setup(context):
    context.register_archive_codec(Archive())
    context.register_format(English())
