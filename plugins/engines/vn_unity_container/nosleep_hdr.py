# SPDX-License-Identifier: GPL-3.0-only
"""Bounded DDS changes in the exact local Unity 6000.0.31f1 No Sleep bundles."""
from hashlib import sha256
from io import BytesIO
import re
from struct import iter_unpack

from scriptneko.sdk import ArchiveIndex, GameAssetError

from .archive import MAX_BLOCK
from .bundle_textures import NodeStream, RangeReader
from .circus_storage import BLOCK, CONFIG, CircusBundle, Patch
from .mermaid_large import MermaidLargeBundle
from .nosleep_hdr_dds import BC6H_UF16, RGBA_HALF, NativeLayout, encode, read
from .serialized import SerializedArchiveCodec, VARIANT
from .texture import describe


ID = 'vn_unity_container:nosleep-hdr-capture'
UNITY = '6000.0.31f1'
CAP = 768*1024**2
HASH = re.compile(r'[a-f0-9]{64}\Z')
CHUNK = 65536


def require(condition, message, code='invalid'):
    if not condition:
        raise GameAssetError(code,message)


class Carrier(MermaidLargeBundle):
    storage_read_limit = MAX_BLOCK

    def inspect(self, source, config=CONFIG):
        result = CircusBundle._inspect(self,source,CONFIG,private_node_limit=CAP)
        state = result.state
        player,at = self._string(source,12)
        engine,_ = self._string(source,at)
        require((state.format,state.flags,player,engine) == (8,0x243,b'5.x.x',UNITY.encode('ascii'))
                and not any(state.metadata[:16]) and not any(state.header_padding+state.data_padding)
                and 0 < state.expanded <= CAP and all(block.flags in (0,3) and
                    0 < block.expanded <= (MAX_BLOCK if block.flags == 0 else BLOCK) for block in state.blocks),
                'No Sleep bundle storage differs from the qualified HDR layout')
        return result


def scoped_slots(carrier, source, rows, check):
    index = carrier.inspect(source)
    reader = RangeReader(source,carrier,index)
    parser = SerializedArchiveCodec()
    expected = {(row['node'],row['key']):row for row in rows}
    selected = {}
    for node in index.state.nodes:
        check()
        if node.flags != 4:
            continue
        name = node.name.decode('ascii')
        if not any(cab == name for cab,_ in expected):
            continue
        stream = NodeStream(reader,node)
        native = parser.inspect(stream,{'variant':VARIANT,'unity_version':UNITY})
        for entry in native.members:
            key = name,entry.key
            target = expected.get(key)
            if target is None:
                continue
            check()
            require(entry.state.class_id == 28, 'Expected a Texture2D native object')
            at = native.state.data_offset+entry.state.relative_offset
            prefix = parser.read(stream,at,min(entry.size,8192))
            facts = describe(prefix,UNITY,entry.size,allow_hdr=True,allow_streaming_mipmaps=True)
            keys = ('format','width','height','mips','complete','object_bytes')
            require((facts.native_format,facts.width,facts.height,facts.mip_count,facts.byte_count,entry.size)
                    == tuple(target[field] for field in keys), 'Captured HDR texture geometry differs')
            native_format = BC6H_UF16 if facts.native_format == 24 else RGBA_HALF
            layout = NativeLayout(facts.width,facts.height,facts.mip_count,native_format)
            require(facts.byte_count == sum(layout.spans), 'Invalid HDR mip byte sizes')
            if facts.stream_path:
                require(facts.stream_path.startswith('archive:/'),'Unexpected HDR sidecar route')
                label = facts.stream_path.rsplit('/',1)[-1].encode('ascii')
                matches = [part for part in index.state.nodes if part.name == label and part.flags == 0]
                require(len(matches) == 1 and 0 <= facts.stream_offset <= matches[0].size-facts.byte_count,
                        'HDR sidecar exceeds its captured node extent')
                start = matches[0].offset+facts.stream_offset
            else:
                require(facts.pixel_offset+facts.byte_count <= entry.size,'Inline HDR exceeds its captured object')
                start = node.offset+at+facts.pixel_offset
            selected[key] = start,layout
    require(selected.keys() == expected.keys(),'Captured HDR members were not found')
    ranges = sorted((start,start+sum(layout.spans)) for start,layout in selected.values())
    require(all(a[1] <= b[0] for a,b in zip(ranges,ranges[1:])), 'Captured HDR ranges overlap')
    return index,reader,selected


def samples(reader, start, size, check):
    blocks = []
    for pos in range(0,size,CHUNK):
        check()
        blocks.append(reader.read(start+pos,min(size-pos,CHUNK)))
    return b''.join(blocks)


def accept_samples(baseline, payload, format, check):
    if format == BC6H_UF16:
        for offset in range(0,len(payload),CHUNK):
            check()
            prior,after = baseline[offset:offset+CHUNK:16],payload[offset:offset+CHUNK:16]
            require(not any(a != b and b & 31 in (19,23,27,31) for a,b in zip(prior,after,strict=True)),
                    'Edited DDS introduces a reserved BC6H block mode')
    else:
        for at in range(0,len(payload),CHUNK):
            check()
            source = iter_unpack('<H',baseline[at:at+CHUNK])
            current = iter_unpack('<H',payload[at:at+CHUNK])
            require(not any(a != b and b & 0x7c00 == 0x7c00 for (a,),(b,) in zip(source,current,strict=True)),
                    'Edited DDS introduces a non-finite half-float sample')


class NoSleepHdrCapture:
    api_version = 1
    can_write = True
    version = '1.0.0'
    codec_id = ID

    def __init__(self,cancellation=None):
        self.cancellation = cancellation

    def check(self):
        if self.cancellation is not None:
            self.cancellation.check()

    @staticmethod
    def validate_config(config):
        require(set(config) == {'size','sha256'} and type(config['size']) is int and 0 < config['size'] <= CAP
                and type(config['sha256']) is str and HASH.fullmatch(config['sha256']),
                'HDR capture requires a pinned source size and checksum','config')

    def inspect(self, source, config):
        self.validate_config(config)
        native = Carrier(self.cancellation).inspect(source)
        require(native.state.size == config['size'],'HDR capture source has an unexpected size','source_fingerprint')
        return ArchiveIndex(self.codec_id,())

    def read_member(self, source, index, member_key, output, config):
        raise GameAssetError('unknown_member','Captured HDR originals are supplied as DDS in the patch creator')

    def rebuild(self, source, index, replacements, output, config):
        require(source is not output and not replacements and index == self.inspect(source,config),
                'HDR capture only exports the unmodified original','contract')
        source.seek(0)
        remaining = config['size']
        checksum = sha256()
        while remaining:
            self.check()
            block = source.read(min(1024**2,remaining))
            require(block and output.write(block) == len(block),'Could not copy captured HDR original')
            remaining -= len(block)
            checksum.update(block)
        require(not source.read(1) and checksum.hexdigest() == config['sha256'],
                'Captured HDR original changed','source_changed')

    def export_dds(self, source, rows, key, check):
        _,reader,slots = scoped_slots(Carrier(self.cancellation),source,rows,check)
        require(key in slots,'Unknown HDR texture')
        at,layout = slots[key]
        return encode(layout,samples(reader,at,sum(layout.spans),check))

    def merge_dds(self, original, existing, output, rows, uploaded, check):
        require(output is not original and output is not existing,'HDR output must be a new file')
        carrier = Carrier(self.cancellation)
        _,stock,before = scoped_slots(carrier,original,rows,check)
        index,reader,after = scoped_slots(carrier,existing,rows,check)
        require(uploaded and uploaded.keys() <= after.keys(),'Unknown HDR texture')
        patches,expected = [],{}
        for key,dds in uploaded.items():
            at,layout = after[key]
            origin,stock_layout = before[key]
            size = sum(layout.spans)
            previous = samples(reader,at,size,check)
            require(stock_layout == layout and samples(stock,origin,size,check) == previous,
                    'A native export already changed this HDR texture','conflict')
            try:
                payload = read(layout,dds)
            except ValueError as problem:
                raise GameAssetError('invalid',str(problem)) from problem
            if payload == previous:
                continue
            accept_samples(previous,payload,layout.dxgi_format,check)
            patches.append(Patch(at,at+size,BytesIO(payload),0))
            expected[key] = sha256(payload).hexdigest()
        if not patches:
            return 0
        carrier.rebuild_blocks(existing,index.state,tuple(sorted(patches,key=lambda row:row.start)),output)
        output.seek(0)
        rebuilt,reopened,observed = scoped_slots(carrier,output,rows,check)
        require(index.state.nodes == rebuilt.state.nodes and after == observed, 'HDR rebuild changed native image geometry')
        for key,pin in expected.items():
            at,layout = observed[key]
            require(sha256(samples(reopened,at,sum(layout.spans),check)).hexdigest() == pin,
                    'Prepared HDR DDS did not survive native readback','output_changed')
        return len(expected)
