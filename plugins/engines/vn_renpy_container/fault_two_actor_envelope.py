"""Local-only envelope for the exact 17,426-byte Fault Two declaration."""
import struct

from scriptneko.sdk import FormatError


MAGIC=b'SNFT2C\x01'
DECLARATION_SIZE=17426
MAX_PROJECTED=32*1024**2


def prefix(metadata):
    return MAGIC+struct.pack('<I',len(metadata))+metadata


def split(raw):
    header=len(MAGIC)+4
    if (type(raw) is not bytes or not header+DECLARATION_SIZE<len(raw)<=MAX_PROJECTED
            or not raw.startswith(MAGIC) or struct.unpack_from('<I',raw,len(MAGIC))[0]!=DECLARATION_SIZE):
        raise FormatError('speaker_metadata','Expected the exact Fault Two metadata envelope')
    return raw[header:header+DECLARATION_SIZE],raw[header+DECLARATION_SIZE:]
