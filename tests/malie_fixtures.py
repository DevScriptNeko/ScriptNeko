"""Synthetic native bytes only; no commercial game data in tests."""
from io import BytesIO
import struct

from scriptneko.sdk import encode_rgba_png

from plugins.malie import cfi


def libp(files):
    nodes = {'': {'flags': 0}}
    for name, raw in files.items():
        parts = name.split('/')
        for i in range(1, len(parts)+1):
            path = '/'.join(parts[:i])
            nodes[path] = {'flags': 1 if i == len(parts) else 0, 'raw': raw if i == len(parts) else b''}
    children = {}
    for name in nodes:
        if name:
            children.setdefault(name.rpartition('/')[0], []).append(name)
    order, ranges = [''], {}
    def emit(parent):
        kids = sorted(children.get(parent, []))
        ranges[parent] = len(order), len(kids)
        order.extend(kids)
        for name in kids:
            if not nodes[name]['flags']:
                emit(name)
    emit('')
    offsets, data, entries = [], bytearray(), bytearray()
    for name in order:
        item = nodes[name]
        if item['flags']:
            data.extend(b'\0' * ((-len(data)) % 1024))
            offsets.append(len(data)//1024)
            index, size = len(offsets)-1, len(item['raw'])
            data.extend(item['raw'])
            data.extend(b'\0' * ((-len(data)) % 16))
        else:
            index, size = ranges[name]
        field = name.rpartition('/')[2].encode('ascii').ljust(22, b'\0')
        entries.extend(struct.pack('<22sHII', field, item['flags'], index, size))
    plain = struct.pack('<4sIII', b'LIBP', len(order), len(offsets), 0) + entries + struct.pack(f'<{len(offsets)}I', *offsets)
    base = (len(plain)+1023)&~1023
    plain = plain.ljust(base,b'\0') + data
    return cfi.transform(bytes(plain), encrypt=True)


def _name(value):
    raw = value.encode('utf-16-le')+b'\0\0'
    return struct.pack('<I', len(raw)|0x80000000)+raw


def script(message='Hello\7\6', *, ruby=False, dynamic=False):
    names = ('MALIE_NAME', '_ms_message', 'tag', 'FrameLayer_SendMessage')
    symbols = b''.join(_name(n)+struct.pack('<5I',0,0,0,i,2) for i,n in enumerate(names))
    functions = b''.join(_name(n)+struct.pack('<3I',i,0,0) for i,n in enumerate(names))
    prefix = struct.pack('<I',len(names))+symbols+struct.pack('<II',0,len(names))+functions+struct.pack('<I',1)+_name('entry')+struct.pack('<I',0)
    strings = "Ren\0<select src='a' text='Choose me'>\0".encode('utf-16-le')
    option_offset = len(strings)
    strings += "Ask what's going on.\0".encode('utf-16-le')
    voice_offset = len(strings)
    strings += 'voice_resource_001\0'.encode('utf-16-le')
    def frame_message(offset, operation):
        prefix = b'\x0f\x11\x54\x06\x11\x01\x25' if dynamic else b'\x0f\x11\x01'
        return (b'\x0a'+struct.pack('<H',offset)+prefix+b'\x11\x10\x27\x1a'
                +b'\x11\x64\x11'+bytes((operation,))+b'\x14\x0d'+struct.pack('<I',1220)+b'\x06\x04\x03\x03')
    code = (b'\x0a\0\0\x2d'+struct.pack('<I',0)+b'\x0f\x2d'+struct.pack('<I',1)
            +b'\x0a\x08\0\x04\x02\x01'+frame_message(option_offset,16)+frame_message(voice_offset,42)+b'\x05')
    raw = message.encode('utf-16-le')
    return prefix+struct.pack('<I',len(strings))+strings+struct.pack('<I',len(code))+code+struct.pack('<III',1,0,len(raw))+struct.pack('<I',len(raw))+raw


def dzi_files(name='data/image/a.dzi', *, shared=False):
    refs = ['a/0/00','a/1/00','a/2/00']
    descriptor = ('DZI\r\n64,32\r\n3\r\n1,1\r\n'+refs[0]+'\r\n1,1\r\n'+refs[1]+'\r\n1,1\r\n'+refs[2]+'\r\n').replace('/','\\').encode('ascii')
    png = encode_rgba_png(256,256,bytes((30,60,90,255))*256*256)
    result = {name:descriptor}
    parent = name.rpartition('/')[0]
    result.update({parent+'/tex/'+ref+'.png':png for ref in refs})
    if shared:
        result[parent+'/b.dzi']=descriptor
    return result


def package():
    from plugins.malie.package import FILES, SCENARIO, UI
    files=dzi_files(shared=True)
    files['data/image/tex/orphan/0/00.png']=encode_rgba_png(1,1,bytes((0,0,0,0)))
    return {FILES[0]:BytesIO(libp(files)),
            FILES[1]:BytesIO(libp({'data/audio.bin':b'opaque'})),
            FILES[2]:BytesIO(libp({'data/source.bin':b'preserved'})),
            FILES[3]:BytesIO(libp({SCENARIO:script(), UI:b'\xef\xbb\xbfkey,Save\tF9\r\r\ncount,Entry %03d\r\r\n'}))}
