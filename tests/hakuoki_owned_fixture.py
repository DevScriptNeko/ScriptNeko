"""Independent synthetic STCM vectors; no game data or code."""
from struct import pack,pack_into

ZERO=0x40000000
INS=__import__('struct').Struct('<4I')


def data(value):
    value+=bytes(-len(value)%4)
    return INS.pack(0,len(value)//4,1,len(value))+value


def fixture():
    raw=bytearray(112)
    raw[:len(b'STCM2L OWNED')]=b'STCM2L OWNED'
    raw[80:92]=b'GLOBAL_DATA\0'
    raw.extend(b'CODE_START_\0')
    def ins(call,op,args=(),payload=b''):
        where=len(raw)
        raw.extend(INS.pack(call,op,len(args),16+12*len(args)+len(payload)))
        for arg in args:
            raw.extend(pack('<3I',*arg))
        raw.extend(payload)
        return where
    def wrapper(selector):
        start=len(raw)
        literal=start+40
        ins(0,17,((literal,ZERO,ZERO),(literal+20,ZERO,ZERO)),data(pack('<I',0))+data(pack('<I',1)))
        ins(0,0xffffff14,((0x80000000,ZERO,ZERO),(literal,ZERO,ZERO)))
        selector_at=len(raw)+112
        ins(0,550,((selector_at,ZERO,ZERO),(0x80000000,ZERO,ZERO),(0xffffff00,ZERO,ZERO))+
            ((ZERO,ZERO,ZERO),)*5,data(pack('<I',selector)))
        ins(0,18)
        ins(0,0)
        return start
    name,message=wrapper(201),wrapper(101)
    main=len(raw)
    for target,text in ((name,b'Owned Actor\0'),(message,b'@#ITOwned words#IT@n#nWords #Name[0] #Color[255,0,0]text@\0')):
        literal=len(raw)+28
        ins(1,target,((literal,ZERO,ZERO),),data(text))
    ins(0,0)
    raw.extend(b'EXPORT_DATA\0')
    export=len(raw)
    raw.extend(pack('<I32sI',0,b'owned_entry',main))
    collection=len(raw)
    raw.extend(b'COLLECTION_LINK\0'+bytes(48))
    pack_into('<4I',raw,32,export,1,0,collection)
    return bytes(raw)

