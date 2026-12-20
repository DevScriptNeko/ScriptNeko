# SPDX-License-Identifier: GPL-3.0-only
"""Pinned local WEE3 carrier admission without an external media executable."""
from hashlib import sha256
from struct import unpack

from scriptneko.sdk import GameAssetError, SingleFileArchiveCodec
from .bundle_textures import RangeReader
from .circus_storage import BLOCK, CONFIG, CircusBundle


ID = 'vn_unity_container:wee3-hd-movie-baseline'
PREFIX = 'WEE3 HD/WEE3_Data/StreamingAssets/'
# CAB VideoClip StreamedResource spans, checked against the pinned native CAB.
SPANS = ((0,919444,''),(919444,1107376,''),(2026820,2495109,''),
         (4521929,165873413,'ed.mp4'),(170395342,1649020,''),(172044362,878041,''),
         (172922403,4555203,''),(177477606,3717887,''),(181195493,72729937,'op.mp4'),
         (253925430,2381841,''))


def need(test, message):
    if not test:
        raise GameAssetError('variant', message)


class Carrier(CircusBundle):
    def inspect(self, source, config=CONFIG):
        hit = self._inspect(source, config, private_node_limit=256 * 1024**2)
        state = hit.state
        need(state.format == 6 and state.flags == 0x43 and not any(state.metadata[:16])
             and not state.header_padding and not state.data_padding, 'Expected the pinned WEE3 UnityFS video carrier')
        code = b'CAB-065dd18caae01e46bb402481ee5f38e2'
        facts = tuple((n.name,n.offset,n.size,n.flags) for n in state.nodes)
        need(facts == ((code,0,7901,4),(code+b'.resource',7901,256307271,0)),
             'The WEE3 video carrier nodes or extents changed')
        need(len(state.blocks)==1956 and all(b.flags in (0,3) and 0<b.expanded<=BLOCK for b in state.blocks),
             'The WEE3 video carrier block layout changed')
        return hit


def vint(read, offset, *, identity=False):
    first = read(offset,1)[0]
    width = 9-first.bit_length()
    need(1<=width<=(4 if identity else 8), 'Malformed bounded EBML element')
    raw = int.from_bytes(read(offset,width),'big')
    if not identity:
        mask = (1 << (7*width))-1
        raw &= mask
        need(raw != mask, 'Unknown-sized elements are outside the prepared video contract')
    return raw,offset+width


def webm(read, size):
    signature, after_id = vint(read,0,identity=True)
    count, payload = vint(read,after_id)
    stop = payload+count
    need(signature==0x1A45DFA3 and stop<min(size,1024),'Expected a bounded EBML header')
    doctype = []
    while payload<stop:
        obj, after_id = vint(read,payload,identity=True)
        n, start = vint(read,after_id)
        payload = start+n
        need(payload<=stop,'EBML header element exceeds its parent')
        if obj==0x4282:
            doctype.append(read(start,n))
    signature, after_id = vint(read,stop,identity=True)
    count, payload = vint(read,after_id)
    need(doctype==[b'webm'] and signature==0x18538067 and payload+count==size,'Expected a complete WebM Segment')


def mp4(read, size):
    atoms, offset = [],0
    while offset<size and len(atoms)<6:
        count, tag = unpack('>I4s',read(offset,8))
        need(8<=count<=size-offset,'Prepared MP4 box exceeds its fixed movie extent')
        atoms.append(tag)
        offset += count
    need(offset==size and atoms in ([b'ftyp',b'free',b'mdat',b'moov'],[b'ftyp',b'free',b'mdat',b'moov',b'free']),
         'Expected the qualified WEE3 MP4 box structure')


class Wee3MovieBaseline(SingleFileArchiveCodec):
    def __init__(self, cancellation=None):
        super().__init__(ID)
        self.cancellation = cancellation

    def verify_prepared_bundle(self, original, edited, expected_fallbacks, checkpoint):
        codec = Carrier(self.cancellation)
        a,b = codec.inspect(original),codec.inspect(edited)
        need(tuple((block.virtual,block.expanded) for block in a.state.blocks)==
             tuple((block.virtual,block.expanded) for block in b.state.blocks), 'WEE3 virtual movie boundaries changed')
        need(a.state.prefix[:a.state.size_field] == b.state.prefix[:b.state.size_field], 'WEE3 Unity header changed')
        initial, fresh = RangeReader(original,codec,a),RangeReader(edited,codec,b)
        cab,resource = a.state.nodes
        need(initial.read(cab.offset,cab.size)==fresh.read(cab.offset,cab.size), 'WEE3 VideoClip metadata changed')
        for offset,size,fallback in SPANS:
            base = resource.offset+offset

            def read(at,length):
                need(0<=at<=at+length<=size and length<=65536,'Prepared WEE3 movie escaped its assigned clip extent')
                return fresh.read(base+at,length)

            if fallback:
                mp4(read,size)
                value = sha256()
                for n in range(0,size,65536):
                    checkpoint()
                    value.update(read(n,min(size-n,65536)))
                need(value.hexdigest()==expected_fallbacks[PREFIX+fallback], 'WEE3 embedded MP4 and loose fallback must match')
            else:
                checkpoint()
                webm(read,size)
