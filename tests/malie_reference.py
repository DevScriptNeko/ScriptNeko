"""Independent scalar CFI reference for synthetic fixtures and real samples."""
import struct

KEY=bytes.fromhex('a4a7a6a1a0a3a2acafaea9a8abaab4b7b6b1b0b3b2bcbfbeb9b8bbbaa1a9b1b9')
ROT=struct.unpack('<4I',b'B5e9gcpvbDEi4C3q')


def rol(value,count):
    count &=31
    return ((value<<count)|(value>>((32-count)&31)))&0xffffffff


def ror(value,count):
    return rol(value,-count)


def decrypt(raw,offset=0):
    result=bytearray()
    for at in range(0,len(raw),16):
        block=bytearray(raw[at:at+16]);first=block[0]
        for j in range(1,16):block[j]^=first
        ix=(offset+at)//16
        words=struct.unpack('<4I',block)
        out=[]
        for j,word in enumerate(words):
            shift=(0,3,6,9)[j]
            key=(ror if j%2==0 else rol)(ROT[j],KEY[(ix+shift)&31]^165)
            amount=KEY[(ix+(12,15,-14,-11)[j])&31]^165
            out.append((ror if j%2==0 else rol)(word^key,amount))
        result.extend(struct.pack('<4I',*out))
    return bytes(result)
