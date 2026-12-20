# SPDX-License-Identifier: GPL-3.0-only
from hashlib import sha256
from io import BytesIO
from .bundle_textures import NodeStream,RangeReader
from .circus_storage import BLOCK,CONFIG,Patch
from .mermaid_large import MermaidLargeBundle
from .nosleep_hdr import accept_samples,samples
from .nosleep_hdr_dds import BC6H_UF16,DDS_HEADER_SIZE,NativeLayout,read
from .serialized import SerializedArchiveCodec,VARIANT
from .texture import describe
from scriptneko.sdk import GameAssetError
from .somnium2_complete import Somnium2AllBundle


BUNDLE = 'scene-m00_06_assets_all_be5ee91dd94ec3e3af6d0cc27fc4c8c3.bundle'
NAME = 'AI_TheSomniumFiles2_Data/StreamingAssets/aa/StandaloneWindows64/'+BUNDLE
STOCK = {'size':297305,'sha256':'66fcec8a0d543cd75376d54a761342e19a4d1445f09008e8d1a3c94062998dc6'}
DESCRIPTOR_PIN = '1d88a2f7f56822ba3c670a33e6eb12bc50fd92940b7d0cbda6361826086b575c'
UNITY = '2020.3.30f1'
KEY = 7961301242917694722
CAP = 16*1024**2
LAYOUT = NativeLayout(1024,1024,11,BC6H_UF16)
BODY = sum(LAYOUT.spans)
def require(valid,message,code='invalid'):
    if not valid:
        raise GameAssetError(code,message)


class Storage(MermaidLargeBundle):
    def inspect(self,source,config=CONFIG):
        bundle = self._inspect(source,config,private_node_limit=CAP)
        state = bundle.state
        player,offset = self._string(source,12)
        engine,_ = self._string(source,offset)
        require((state.format,state.flags,player,engine)==(7,0x43,b'5.x.x',UNITY.encode())
                and not any(state.metadata[:16]+state.header_padding+state.data_padding)
                and len(state.nodes)==2 and state.size<CAP and state.expanded<CAP
                and all(block.flags in (0,3) and 0<block.expanded<=BLOCK for block in state.blocks),
                'The exact lighting UnityFS layout differs')
        main,stream = state.nodes
        require(main.flags==4 and main.offset==0 and stream.flags==0 and stream.name==main.name+b'.resS'
                and stream.offset==main.size and stream.offset+stream.size==state.expanded,
                'The exact lighting UnityFS resource pair differs')
        return bundle


def locate(carrier,source):
    bundle = carrier.inspect(source)
    main,sidecar = bundle.state.nodes
    reader = RangeReader(source,carrier,bundle)
    node = NodeStream(reader,main)
    parser = SerializedArchiveCodec()
    index = parser.inspect(node,{'variant':VARIANT,'unity_version':UNITY})
    matches = [record for record in index.members if record.state.path_id==KEY]
    require(len(matches)==1,'The lighting Texture2D is not unique','lineage')
    item = matches[0]
    require(item.state.class_id==28 and item.size<=8192,'The lighting Texture2D descriptor differs','lineage')
    offset = index.state.data_offset+item.state.relative_offset
    raw = parser.read(node,offset,item.size)
    require(sha256(raw).hexdigest()==DESCRIPTOR_PIN,'The exact lighting descriptor differs','lineage')
    facts = describe(raw,UNITY,item.size,allow_hdr=True,allow_streaming_mipmaps=True)
    require((facts.native_format,facts.width,facts.height,facts.mip_count,facts.byte_count)==(24,1024,1024,11,BODY)
            and facts.stream_path==f'archive:/{main.name.decode()}/{sidecar.name.decode()}'
            and 0<=facts.stream_offset<=sidecar.size-BODY,'The qualified mip or stream layout differs','lineage')
    return bundle,reader,sidecar.offset+facts.stream_offset


def stock_ranges(carrier,old_stream,old,new_stream,new,check):
    ranges = []
    for a,b in zip(old.state.blocks,new.state.blocks,strict=True):
        check()
        require((a.virtual,a.expanded,a.flags)==(b.virtual,b.expanded,b.flags),'Rebuild changed UnityFS block geometry')
        if a.stored!=b.stored or carrier._read(old_stream,a.physical,a.stored)!=carrier._read(
                new_stream,b.physical,b.stored):
            continue
        if ranges and ranges[-1][0]+ranges[-1][2]==a.physical and ranges[-1][1]+ranges[-1][2]==b.physical:
            source,target,count = ranges.pop()
            ranges.append((source,target,count+a.stored))
        else:
            ranges.append((a.physical,b.physical,a.stored))
    require(bool(ranges),'The lighting edit has no byte-identical stock copy ranges')
    return tuple(ranges)



class Somnium2LightingArchive(Somnium2AllBundle):
    codec_id = 'vn_unity_container:somnium2-lighting-hdr'

    def merge_lighting_dds(self, stock, output, incoming, check):
        try:
            rendered = bytes(read(LAYOUT,incoming))
        except ValueError as error:
            raise GameAssetError('invalid',str(error)) from error
        carrier = Storage()
        old,reader,start = locate(carrier,stock)
        current = samples(reader,start,BODY,check)
        require(current!=rendered,'The prepared lighting DDS contains no change')
        accept_samples(current,rendered,BC6H_UF16,check)
        carrier.rebuild_blocks(stock,old.state,(Patch(start,start+BODY,BytesIO(rendered),0),),output)
        new,fresh,reopened = locate(carrier,output)
        require(old.state.nodes==new.state.nodes and start==reopened and samples(fresh,start,BODY,check)==rendered,
                'The prepared lighting texture failed native readback','readback')
        return stock_ranges(carrier,stock,old,output,new,check)
