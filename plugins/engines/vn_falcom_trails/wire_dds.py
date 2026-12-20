# SPDX-License-Identifier: GPL-3.0-only
"""Header fields of the witnessed plain Falcom DDS resources."""

from struct import unpack_from


def fact(raw, extent):
    if len(raw)<128 or raw[:4]!=b'DDS ' or unpack_from('<I',raw,4)[0]!=124 or unpack_from('<I',raw,76)[0]!=32:
        return ('unknown-or-wrapped-dds',)
    height,width,pitch,depth,levels=unpack_from('<5I',raw,12)
    pixel_flags,=unpack_from('<I',raw,80)
    fourcc=raw[84:88]
    mask=unpack_from('<5I',raw,88)
    caps2,=unpack_from('<I',raw,112)
    if not (1<=width<=32768 and 1<=height<=32768 and levels<=32):
        return ('invalid-native-dds-dimensions',)
    geom=()
    if fourcc==b'DX10':
        if len(raw)!=148:
            return ('truncated-dx10-header',)
        dxgi,dimension,misc,array,alpha=unpack_from('<5I',raw,128)
        clazz='dxgi:'+str(dxgi)
        geom=(dimension,misc,array,alpha)
    elif fourcc.strip(b'\0'):
        clazz='fourcc:'+fourcc.decode('ascii',errors='backslashreplace')
    else:
        clazz='mask:'+':'.join(f'{v:x}' for v in (pixel_flags,*mask))
    return clazz,width,height,pitch,depth,levels or 1,caps2,geom,extent

