"""Private immutable compressed snapshots for the reviewed SeaBed bundle reader.

SPDX-License-Identifier: GPL-3.0-only
Bind every captured physical byte to the freshly inspected full-source SHA256.
Cached compressed blocks belong only to that immutable capture; mutable public
streams never use a descriptor-only cache. Public archive defaults are unchanged.
"""
from hashlib import sha256

from scriptneko.sdk import GameAssetError
from .archive import _size
from .bundle_textures import RangeReader, NodeStream

MAX_CAPTURE = 2 * 1024**3
CHUNK = 65536


def fail(code, message):
    raise GameAssetError(code,message)


class ImmutableInput:
    __slots__ = ('_raw','_position')

    def __init__(self, raw):
        if type(raw) is not bytes:
            fail('stream','Immutable SeaBed capture requires exact bytes')
        self._raw, self._position = raw, 0

    def tell(self):
        return self._position

    def seek(self, offset, whence=0):
        if type(offset) is not int or type(whence) is not int or whence not in (0,1,2):
            fail('stream','Invalid immutable SeaBed source seek')
        position = offset + (self._position if whence==1 else len(self._raw) if whence==2 else 0)
        if position < 0:
            fail('stream','Negative immutable SeaBed source seek')
        self._position = position
        return position

    def read(self, count):
        if type(count) is not int or not 0 <= count <= CHUNK:
            fail('stream','Immutable SeaBed source reads remain bounded')
        end = min(self._position+count,len(self._raw))
        result = self._raw[min(self._position,len(self._raw)):end]
        self._position += len(result)
        return result


class SnapshotDecoder:
    """Reuse exact immutable packed byte objects, not caller/source metadata."""
    def __init__(self, codec, source, state):
        self.codec, self.source = codec, source
        self.range_cache_limit = codec.range_cache_limit
        self.blocks = {(block.physical,block.stored) for block in state.blocks if block.flags&63}
        self.packed = {}
        self.retained = 0

    def _read(self, source, offset, count):
        if source is not self.source:
            fail('stream','SeaBed block cache requires its private immutable capture')
        key = (offset,count)
        if key in self.blocks:
            if key not in self.packed:
                raw = self.codec._read(source,offset,count)
                if type(raw) is not bytes or len(raw)!=count or self.retained+count>len(source._raw):
                    fail('limit','Immutable packed-block cache exceeds its captured physical extent')
                self.packed[key] = raw
                self.retained += count
            return self.packed[key]
        return self.codec._read(source,offset,count)

    def _decode(self, raw, expected, method, limit):
        return self.codec._decode(raw,expected,method,limit)

    def _block_limit(self, method):
        return self.codec._block_limit(method)


def sealed_nodes(reader, index, codec):
    """Called only with a fresh inspected private index, before output callbacks."""
    state = index.state
    source = reader.source
    if (type(state.source_sha256) is not bytes or len(state.source_sha256)!=32
            or type(state.size) is not int or not 0 < state.size <= MAX_CAPTURE or _size(source)!=state.size):
        fail('bounds','SeaBed immutable capture exceeds its exact reviewed physical source bounds')
    chunks, captured, digest = [], 0, sha256()
    for raw in codec._blocks(source,0,state.size):
        if type(raw) is not bytes or not 0 < len(raw) <= CHUNK or captured+len(raw)>state.size:
            fail('stream','SeaBed immutable capture returned invalid source chunks')
        digest.update(raw)
        chunks.append(raw)
        captured += len(raw)
    if captured!=state.size or digest.digest()!=state.source_sha256 or _size(source)!=state.size:
        fail('conflict','Physical bytes captured for SeaBed differ from the fresh complete source witness')
    snapshot = ImmutableInput(b''.join(chunks))
    proxy = SnapshotDecoder(codec,snapshot,state)
    private_reader = RangeReader(snapshot,proxy,index)
    return {node.name:NodeStream(private_reader,node.state) for node in codec.nodes(index)}
