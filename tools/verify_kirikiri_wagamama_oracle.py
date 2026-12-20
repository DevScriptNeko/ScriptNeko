"""Independent acceptance readers, never imported by the product plugin.

No PE/script/VM execution. Scalar Cx equations were separately audited by the
Malie agent against pinned native generator facts and MIT format documentation.
"""
from functools import lru_cache
from hashlib import md5, sha256
import json
from pathlib import Path
import struct
import zlib

MASK = 0xffffffff
WORK = Path(__file__).resolve().parents[1]
FACTS = json.loads((WORK/'plugins/kirikiri/data/wagamama-cx.json').read_text())['fields']

def derive(facts, seed, value):
    state, spent = seed, 0
    trials = []
    args = (value & MASK, ~value & MASK)
    def rng():
        nonlocal state
        old = state
        state = (old * 1103515245 + 12345) & MASK
        return (state ^ (old << 16) ^ (old >> 16)) & MASK
    def room(*sizes):
        nonlocal spent
        for size in sizes:
            if spent + size > 128:
                return False
            spent += size
        return True
    def expression(depth, unary):
        if depth == 1:
            variant = facts['PrologOrder'][rng() % 3]
            if variant == 1:
                return args if room(2) else None
            if variant == 2:
                if not room(5, 2):
                    return None
                slot = rng() & 1023
                if not room(4, 0):
                    return None
                constant = ~facts['ControlBlock'][slot] & MASK
            else:
                if not room(1):
                    return None
                constant = rng()
                if not room(4):
                    return None
            return constant, constant
        if not unary and not room(1):
            return None
        left = expression(depth - 1, rng() % 2 == 0)
        if left is None:
            return None
        if unary:
            operation = facts['EvenBranchOrder'][rng() & 7]
            if operation == 0:
                if not room(2): return None
                out = tuple(a ^ MASK for a in left)
            elif operation == 1:
                if not room(1): return None
                out = tuple(a - 1 for a in left)
            elif operation == 2:
                if not room(2): return None
                out = tuple(0 - a for a in left)
            elif operation == 3:
                if not room(1): return None
                out = tuple(a + 1 for a in left)
            elif operation == 4:
                if not room(5, 1, 4, 3): return None
                out = tuple(~facts['ControlBlock'][a & 1023] for a in left)
            elif operation == 5:
                if not room(1, 2, 2, 4, 1, 4, 2, 2, 2, 1): return None
                out = tuple(((a >> 1) & 0x55555555) | ((a << 1) & 0xaaaaaaaa) for a in left)
            elif operation == 6:
                if not room(1): return None
                immediate = rng()
                if not room(4): return None
                out = tuple(a ^ immediate for a in left)
            else:
                adding = rng() & 1
                if not room(1): return None
                immediate = rng()
                if not room(4): return None
                out = tuple(a + immediate if adding else a - immediate for a in left)
        else:
            if not room(2): return None
            right = expression(depth - 1, rng() % 2 == 0)
            if right is None:
                return None
            operation = facts['OddBranchOrder'][rng() % 6]
            costs = ((1, 2, 3, 2, 1), (1, 2, 3, 2, 1), (2,), (2, 2), (3,), (2,))
            if not room(*costs[operation], 1): return None
            operations = (lambda a, b: b >> (a % 16), lambda a, b: b << (a % 16),
                          lambda a, b: a + b, lambda a, b: a - b,
                          lambda a, b: a * b, lambda a, b: b - a)
            out = tuple(operations[operation](a, b) for a, b in zip(left, right))
        return tuple(a & MASK for a in out)
    for depth in (5, 4, 3, 2, 1):
        spent = 0
        assert room(5, 4)
        result = expression(depth, False)
        if result is not None and room(5, 1):
            return result, state, spent, depth, trials
        trials.append((depth, spent, state))
    raise AssertionError('No admitted algebra recurrence fits the budget')


@lru_cache(maxsize=4096)
def pair(key):
    return derive(FACTS, key & 127, key >> 7)[0]


def cipher(data, key, logical=0):
    """Independent split/point equations, using separately derived scalars."""
    boundary = (key & 723) + 1246
    result = bytearray(data)
    for start,end,phase in ((logical,min(logical+len(data),boundary),key),
                            (max(logical,boundary),logical+len(data),key^(key>>16))):
        if start >= end:
            continue
        a,b = pair(phase)
        positions = [b>>16,b&65535]
        positions[1] += positions[0] == positions[1]
        value = a&255
        if value == 0:
            value = 1
        offset = start-logical
        result[offset:end-logical] = bytes(data[offset:end-logical]).translate(bytes(i^value for i in range(256)))
        for address,mask in zip(positions,((a>>8)&255,(a>>16)&255)):
            if start <= address < end:
                result[address-logical] ^= mask
    return bytes(result)


def records(raw):
    offset = 0
    while offset < len(raw):
        assert offset+12 <= len(raw)
        tag,length = struct.unpack_from('<4sQ',raw,offset)
        value = raw[offset+12:offset+12+length]
        assert len(value) == length
        yield tag,value,raw[offset:offset+12+length]
        offset += 12+length
    assert offset == len(raw)


def wire_index(source, marker_hash='576dc9c433de7a3cae39094f7de4356270dc44fce586de6ce7f561cbdc7e7fb0'):
    source.seek(0)
    header = source.read(23)
    assert header[:11] == b'XP3\r\n \n\x1a\x8bg\x01' and header[19:] == b'\x01\0\0\0'
    pointer = struct.unpack_from('<Q',header,11)[0]
    rows,names,seen = [],{},set()
    while True:
        assert pointer not in seen and len(seen)<256
        seen.add(pointer)
        source.seek(pointer)
        flags,packed = struct.unpack('<BQ',source.read(9))
        assert flags in (0,1,128,129)
        original = struct.unpack('<Q',source.read(8))[0] if flags&1 else packed
        compressed = source.read(packed)
        value = zlib.decompress(compressed) if flags&1 else compressed
        assert len(value) == original
        following = struct.unpack('<Q',source.read(8))[0] if flags&128 else None
        for tag,body,whole in records(value):
            if tag == b'hnfn':
                checksum,units = struct.unpack_from('<IH',body)
                assert len(body)==units*2+8 and body[-2:]==b'\0\0'
                name = body[6:-2].decode('utf-16le')
                digest = md5(name.lower().encode('utf-16le')).hexdigest()
                assert digest not in names
                names[digest] = (name,checksum,whole)
            elif tag == b'File':
                if not rows and marker_hash is not None:
                    assert sha256(body).hexdigest()==marker_hash
                    rows.append({'marker_wire':whole})
                    continue
                fields = {kind:payload for kind,payload,_ in records(body)}
                info = fields[b'info']
                flags_,size,packed_,units = struct.unpack_from('<IQQH',info)
                native = info[22:22+units*2].decode('utf-16le')
                checksum = struct.unpack('<I',fields[b'adlr'])[0]
                segments = list(struct.iter_unpack('<IQQQ',fields[b'segm']))
                rows.append({'slot':len(rows),'native_name':native,'flags':flags_,
                             'size':size,'packed':packed_,'checksum':checksum,
                             'segments':segments,'wire':whole,'fields':fields})
        if following is None:
            break
        pointer = following
    real = rows[1:] if marker_hash is not None else rows
    for row in real:
        bound = names.get(row['native_name'])
        if bound:
            row['name'],checksum,row['hnfn_wire'] = bound
            assert checksum == row['checksum']
            row['bound'] = True
        else:
            assert row['native_name']=='startup.tjs'
            row.update(name='__native__/unmapped-startup.tjs',bound=False)
    return real


def wire_chunks(source,row):
    position = 0
    for flag,offset,size,packed in row['segments']:
        source.seek(offset)
        remaining,emitted = packed,0
        decoder = zlib.decompressobj() if flag else None
        while remaining:
            data = source.read(min(64*1024,remaining))
            assert data
            remaining -= len(data)
            while data:
                value = decoder.decompress(data,1024**2) if decoder else data
                data = decoder.unconsumed_tail if decoder else b''
                emitted += len(value)
                assert emitted <= size
                if row['bound']:
                    value = cipher(value,row['checksum'],position)
                position += len(value)
                yield value
        assert emitted == size and (decoder is None or (decoder.eof and not decoder.unused_data))
    assert position == row['size']


def wire_raw(source,row):
    return b''.join(wire_chunks(source,row))


def tlg5_pixels(raw):
    """Standalone TLG5 decode, separate bytewise reconstruction and LZSS."""
    if raw[:11] == b'TLG0.0\0sds\x1a':
        length = struct.unpack_from('<I',raw,11)[0]
        assert 15+length <= len(raw) and raw[15:26] == b'TLG5.0\0raw\x1a'
        raw = raw[15:15+length]
    assert raw[:11] == b'TLG5.0\0raw\x1a'
    channels = raw[11]
    width,height,block_height = struct.unpack_from('<III',raw,12)
    assert channels in (3,4) and 0<width<=8192 and 0<height<=8192 and width*height<=16000000
    count = (height+block_height-1)//block_height
    sizes = struct.unpack_from('<'+str(count)+'I',raw,24)
    at = 24+count*4
    dictionary,ring = bytearray(4096),0
    pixels = bytearray(width*height*4)
    if channels==3:
        pixels[3::4] = b'\xff'*(width*height)
    for block,y in enumerate(range(0,height,block_height)):
        start = at
        rows = min(block_height,height-y)
        planes = []
        for _channel in range(channels):
            method,length = struct.unpack_from('<BI',raw,at)
            at += 5
            packed = raw[at:at+length]
            at += length
            if method==1:
                assert length in (rows*width,block_height*width)
                plain = packed[:rows*width]
            else:
                assert method==0
                plain = bytearray()
                cursor = 0
                while cursor<len(packed):
                    flags = packed[cursor]
                    cursor += 1
                    for bit in range(8):
                        if cursor==len(packed):
                            break
                        if flags&(1<<bit):
                            first,second = packed[cursor:cursor+2]
                            cursor += 2
                            address = first|((second&15)<<8)
                            amount = (second>>4)+3
                            if amount==18:
                                amount += packed[cursor]
                                cursor += 1
                            for _ in range(amount):
                                value = dictionary[address]
                                address = (address+1)&4095
                                plain.append(value)
                                dictionary[ring] = value
                                ring = (ring+1)&4095
                        else:
                            value = packed[cursor]
                            cursor += 1
                            plain.append(value)
                            dictionary[ring] = value
                            ring = (ring+1)&4095
                assert len(plain)==rows*width
            planes.append(plain)
        assert at-start==sizes[block]
        for row in range(rows):
            horizontal = [0]*channels
            for x in range(width):
                index = row*width+x
                residuals = [planes[c][index] for c in range(channels)]
                residuals[0] += residuals[1]
                residuals[2] += residuals[1]
                address = ((y+row)*width+x)*4
                for c in range(channels):
                    horizontal[c] = (horizontal[c]+residuals[c])&255
                    pixels[address+c] = (horizontal[c]+(pixels[address-width*4+c] if y+row else 0))&255
    assert at==len(raw)
    # TLG wire planes are B,G,R,A.
    pixels[0::4],pixels[2::4] = pixels[2::4],pixels[0::4]
    return width,height,bytes(pixels)


class SourceOverlay:
    """Seekable virtual rebuilt file; retain only append data and tiny patches.

    The original prefix stays in a separate rb stream, whose copied writes are
    checked against source bytes. This avoids creating a full corpus copy.
    """
    def __init__(self,source):
        self.source = source
        source.seek(0,2)
        self.base_size = source.tell()
        self.tail = bytearray()
        self.patches = {}
        self.position = 0

    def tell(self):
        return self.position

    def seek(self,offset,whence=0):
        self.position = offset if whence==0 else (self.position+offset if whence==1 else self.base_size+len(self.tail)+offset)
        assert self.position>=0
        return self.position

    def write(self,raw):
        start = self.position
        if start<self.base_size:
            length = min(len(raw),self.base_size-start)
            self.source.seek(start)
            if self.source.read(length)!=raw[:length]:
                assert length<=8
                self.patches[start] = raw[:length]
            raw = raw[length:]
            self.position += length
        if raw:
            offset = self.position-self.base_size
            assert offset<=len(self.tail) and len(self.tail)+len(raw)<128*1024**2
            self.tail[offset:offset+len(raw)] = raw
            self.position += len(raw)
        return self.position-start

    def read(self,count=-1):
        if count<0:
            count = self.base_size+len(self.tail)-self.position
        count = min(count,self.base_size+len(self.tail)-self.position)
        if count<=0:
            return b''
        start = self.position
        result = bytearray()
        if start<self.base_size:
            length = min(count,self.base_size-start)
            self.source.seek(start)
            result.extend(self.source.read(length))
            for offset,data in self.patches.items():
                left,right = max(start,offset),min(start+length,offset+len(data))
                if left<right:
                    result[left-start:right-start] = data[left-offset:right-offset]
        if len(result)<count:
            offset = max(start,self.base_size)-self.base_size
            result.extend(self.tail[offset:offset+count-len(result)])
        self.position += len(result)
        return bytes(result)


def psb_fields(raw):
    """Independent typed leaf projection and resources for PSB2/3 acceptance."""
    signature,version,flags = struct.unpack_from('<4sHH',raw)
    assert signature==b'PSB\0' and version in (2,3) and flags==0
    head,names_at,strings_at,string_data,resource_at,lengths_at,resource_data,entries = struct.unpack_from('<8I',raw,8)
    assert head==names_at==(40 if version==2 else 44)
    if version==3:
        assert struct.unpack_from('<I',raw,40)[0]==zlib.adler32(raw[8:40])

    def array(at):
        width = raw[at]-12
        assert 1<=width<=4
        length = int.from_bytes(raw[at+1:at+1+width],'little')
        assert length<1000000
        at += 1+width
        item_width = raw[at]-12
        assert 1<=item_width<=4
        at += 1
        return [int.from_bytes(raw[at+i*item_width:at+(i+1)*item_width],'little') for i in range(length)],at+length*item_width

    bases,at = array(names_at)
    parents,at = array(at)
    terminals,at = array(at)
    names = []
    for terminal in terminals:
        cursor,decoded = parents[terminal],[]
        while cursor:
            parent = parents[cursor]
            decoded.append(cursor-bases[parent])
            cursor = parent
        names.append(bytes(reversed(decoded)).decode('utf-8'))
    string_offsets,_ = array(strings_at)
    strings = [raw[string_data+offset:raw.index(0,string_data+offset,resource_at)].decode('utf8') for offset in string_offsets]
    offsets,_ = array(resource_at)
    lengths,_ = array(lengths_at)
    resources = [raw[resource_data+offset:resource_data+offset+length] for offset,length in zip(offsets,lengths,strict=True)]
    fields,orders,active = {},{},set()

    def node(at,path,depth=0):
        assert depth<128 and at not in active and entries<=at<strings_at
        active.add(at)
        tag = raw[at]
        cursor = at+1
        if tag in (32,33):
            keys = None
            if tag==33:
                keys,cursor = array(cursor)
                keys = [names[k] for k in keys]
            offsets,cursor = array(cursor)
            labels = keys if keys is not None else list(range(len(offsets)))
            orders[path] = (tag,tuple(labels))
            for label,offset in zip(labels,offsets,strict=True):
                node(cursor+offset,path+(label,),depth+1)
        elif 21<=tag<=24:
            index = int.from_bytes(raw[cursor:cursor+tag-20],'little')
            fields[path] = ('text',strings[index])
        elif 25<=tag<=28:
            index = int.from_bytes(raw[cursor:cursor+tag-24],'little')
            fields[path] = ('resource',index)
        elif 13<=tag<=20:
            values,end = array(at)
            fields[path] = (tag,raw[at:end])
        else:
            width = (tag-4 if 5<=tag<=12 else (4 if tag==30 else 8 if tag==31 else 0))
            assert tag in range(13) or tag in (29,30,31)
            fields[path] = (tag,raw[at:cursor+width])
        active.remove(at)
    node(entries,())
    return fields,orders,resources

