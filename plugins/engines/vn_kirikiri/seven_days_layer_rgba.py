# SPDX-License-Identifier: GPL-3.0-only
"""Isolated 8-bit RGB(A) layer transport for the observed PSD/PSB records."""
from dataclasses import dataclass
from struct import Struct, unpack_from


MAX_PIXELS = 4_000_000
HEADER = Struct('>4sH6sHIIHH')


def check(condition, message):
    if not condition:
        raise ValueError(message)


def length(raw, offset, size):
    end = offset+size
    check(0<=offset<end<=len(raw),'Truncated length field')
    return int.from_bytes(raw[offset:end],'big')


def unpack_row(raw, width):
    decoded = bytearray()
    position = 0
    while position<len(raw):
        control = raw[position]
        position += 1
        if control < 128:
            count = control+1
            check(position+count<=len(raw) and len(decoded)+count<=width,'Invalid PackBits literal')
            decoded.extend(raw[position:position+count])
            position += count
        elif control > 128:
            count = 257-control
            check(position<len(raw) and len(decoded)+count<=width,'Invalid PackBits run')
            decoded.extend(bytes([raw[position]])*count)
            position += 1
    check(len(decoded)==width,'PackBits row does not match layer width')
    return decoded


@dataclass(frozen=True)
class Channel:
    identity: int
    size_field: int
    offset: int
    size: int


@dataclass(frozen=True)
class RasterLayer:
    index: int
    width: int
    height: int
    channels: tuple


def scan(raw):
    check(HEADER.size<=len(raw)<=32*1024**2,'Unexpected document size')
    signature,version,reserved,channels,height,width,depth,mode = HEADER.unpack_from(raw)
    check(signature==b'8BPS' and version in (1,2) and reserved==bytes(6),'Unsupported PSD/PSB header')
    check(depth==8 and mode==3 and channels in (3,4) and 0<width*height<=MAX_PIXELS,'Unsupported RGB canvas')
    position = HEADER.size
    for _ in range(2):
        position += 4+length(raw,position,4)
    size_width = 4 if version==1 else 8
    outer = position
    inner = outer+size_width
    outer_end = inner+length(raw,outer,size_width)
    position = inner+size_width
    info_end = position+length(raw,inner,size_width)
    check(position+2<=info_end<=outer_end<=len(raw)-2,'Invalid layer section extent')
    count, = unpack_from('>h',raw,position)
    check(0<abs(count)<=256,'Unsupported layer count')
    position += 2
    records = []
    for index in range(abs(count)):
        check(position+18<=info_end,'Truncated layer record')
        top,left,bottom,right,number = unpack_from('>iiiiH',raw,position)
        position += 18
        check(number<=64 and position+number*(2+size_width)+16<=info_end,'Truncated channel records')
        channels = []
        for _ in range(number):
            identity, = unpack_from('>h',raw,position)
            field = position+2
            channels.append((identity,field,length(raw,field,size_width)))
            position = field+size_width
        check(raw[position:position+4] in (b'8BIM',b'8B64'),'Invalid layer signature')
        position += 12
        position += 4+length(raw,position,4)
        check(position<=info_end,'Layer extra data crosses section')
        records.append((index,right-left,bottom-top,channels))
    layers = []
    for index,width,height,channels in records:
        packed = []
        for identity,field,size in channels:
            check(position+size<=info_end,'Layer channel crosses section')
            if identity in (0,1,2,-1):
                packed.append(Channel(identity,field,position,size))
            position += size
        identities = {channel.identity for channel in packed}
        if (identities in ({0,1,2},{0,1,2,-1}) and len(identities)==len(packed)
                and 0<width*height<=MAX_PIXELS and width>0 and height>0
                and all(channel.size>=2 and length(raw,channel.offset,2) in (0,1) for channel in packed)):
            layers.append(RasterLayer(index,width,height,tuple(packed)))
    padding = raw[position:info_end]
    check(len(padding)<=3 and padding==bytes(len(padding)),'Invalid layer padding')
    return layers,(size_width,outer,inner,position,info_end,outer_end)


def plane(raw, channel, width, height, row_size_width):
    start,end = channel.offset,channel.offset+channel.size
    compression = length(raw,start,2)
    if compression==0:
        check(end-start-2==width*height,'Invalid raw layer channel size')
        return raw[start+2:end]
    check(compression==1,'Unsupported layer compression')
    table = start+2
    position = table+height*row_size_width
    check(position<=end,'Truncated PackBits row table')
    decoded = bytearray()
    for y in range(height):
        size = length(raw,table+y*row_size_width,row_size_width)
        check(position+size<=end,'PackBits row crosses channel')
        decoded.extend(unpack_row(raw[position:position+size],width))
        position += size
    check(position==end,'Unexpected PackBits channel suffix')
    return bytes(decoded)


def rgba(raw, layer, size_width):
    row_size_width = size_width//2
    count = layer.width*layer.height
    result = bytearray(b'\xff'*(count*4))
    for channel in layer.channels:
        component = 3 if channel.identity==-1 else channel.identity
        result[component::4] = plane(raw,channel,layer.width,layer.height,row_size_width)
    return bytes(result)


def replace_layer(raw, index, edited_pixels):
    layers,layout = scan(raw)
    layer, = [layer for layer in layers if layer.index==index]
    size_width,outer,inner,data_end,info_end,outer_end = layout
    original = rgba(raw,layer,size_width)
    check(len(original)==len(edited_pixels),'Replacement data do not match the layer')
    if original==edited_pixels:
        return raw
    if not any(channel.identity==-1 for channel in layer.channels):
        check(original[3::4]==edited_pixels[3::4],'Layer cannot acquire an alpha channel')
    updates = []
    delta = 0
    for channel in layer.channels:
        component = 3 if channel.identity==-1 else channel.identity
        replacement_plane = edited_pixels[component::4]
        if original[component::4]==replacement_plane:
            continue
        # The format allows independent raw or compressed channel data.
        # Raw replacement keeps encoding deterministic and bounded by geometry.
        replacement = b'\0\0'+replacement_plane
        delta += len(replacement)-channel.size
        updates.append((channel.offset,channel.size,replacement))
        updates.append((channel.size_field,size_width,len(replacement).to_bytes(size_width,'big')))
    old_padding = info_end-data_end
    # Preserve observed PSB four-byte / PSD even-length layer-info alignment.
    alignment = 4 if size_width==8 else 2
    new_info_unpadded = length(raw,inner,size_width)-old_padding+delta
    padding = (-new_info_unpadded)%alignment
    delta += padding-old_padding
    updates.extend(((data_end,old_padding,bytes(padding)),
                    (inner,size_width,(new_info_unpadded+padding).to_bytes(size_width,'big')),
                    (outer,size_width,(outer_end-inner+delta).to_bytes(size_width,'big'))))
    for start,count,data in sorted(updates,reverse=True):
        raw = raw[:start]+data+raw[start+count:]
    fresh,new_layout = scan(raw)
    target, = [item for item in fresh if item.index==index]
    check(rgba(raw,target,new_layout[0])==edited_pixels,'Replacement failed native readback')
    return raw
