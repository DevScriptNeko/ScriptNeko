# SPDX-License-Identifier: GPL-3.0-only
"""Four-channel lossless TLG6 with opt-in opaque RGB. See vn_iro_tlg/FORMAT.md."""
from struct import unpack_from, pack
import numpy as np
from .tlg5 import Slide
from scriptneko.sdk import GameAssetError

try:
    from numba import njit
except ImportError:
    def njit(**options):
        return lambda f: f

HEADER = b'TLG6.0\0raw\x1a\x04\0\0\0'
RGB_HEADER = b'TLG6.0\0raw\x1a\x03\0\0\0'
# Cumulative Rice bucket boundaries at the four steps of the adaptive window.
LIMITS = np.array(((3,10,25,52,115,223,446,894),
                   (3,8,21,45,96,191,383,767),
                   (2,7,19,40,79,165,320,640),
                   (2,5,14,32,65,126,255,513)), dtype=np.int32)
K = np.stack([np.searchsorted(lim, np.arange(1024), side='right') for lim in LIMITS]).astype(np.int32)
# Each pair represents an elementary row addition in B,G,R order.
OPS = ('','bgrg','gb rg','gr bg','br gb rg','br gb','bg','gb','rg',
       'rb gr bg','br gr','gb rb','rb gr','bg rb gr','gr bg rb','gb gb rb rb')
MIX = np.tile(np.eye(3, dtype=np.int32), (16,1,1))
for index, operations in enumerate(OPS):
    code = ['bgr'.index(c) for c in operations.replace(' ', '')]
    for dst, src in zip(code[::2],code[1::2]):
        MIX[index,dst] += MIX[index,src]
UNMIX = np.rint(np.linalg.inv(MIX)).astype(np.int32)


def require(ok, text):
    if not ok:
        raise GameAssetError('format', text)


@njit(nogil=True, boundscheck=True)
def unpack_plane(data, limit, output):
    # All input spans are extended by four private zero bytes for lookahead.
    cursor = 1
    filled = 0
    nonzero = int(data[0]) & 1
    total, phase = 0, 3
    while filled < len(output):
        bits = 0
        while cursor < limit and (data[cursor//8] >> (cursor%8)) & 1 == 0:
            bits += 1
            if bits > 17:
                return False
            cursor += 1
        cursor += 1
        count = 1 << bits
        for i in range(bits):
            count |= ((int(data[cursor//8]) >> (cursor%8)) & 1) << i
            cursor += 1
        if filled + count > len(output) or cursor > limit:
            return False
        end = filled + count
        if nonzero:
            while filled < end:
                if cursor >= limit or total >= 1024:
                    return False
                n = cursor//8
                word = (int(data[n]) + (int(data[n+1]) << 8) + (int(data[n+2]) << 16)
                        + (int(data[n+3]) << 24)) >> (cursor & 7)
                if word:
                    q = 0
                    while not word & 1:
                        word >>= 1
                        q += 1
                    cursor += q+1
                else:
                    if (n+5)*8 > limit:
                        return False
                    q = int(data[n+4])
                    cursor = (n+5)*8
                width = int(K[phase,total])
                if cursor + width > limit:
                    return False
                i = cursor//8
                pair = int(data[i]) + (int(data[i+1]) << 8)
                value = (q << width) + ((pair >> (cursor & 7)) & ((1 << width)-1))
                if value > 254:
                    return False
                cursor += width
                half = value >> 1
                output[filled] = ((half+1) if value & 1 else (-half-1)) & 255
                total += half
                phase -= 1
                if phase < 0:
                    total >>= 1
                    phase = 3
                filled += 1
        else:
            output[filled:end] = 0
            filled = end
        nonzero ^= 1
    return cursor == limit


@njit(nogil=True, boundscheck=True)
def transform(image, y0, selectors, planes, encode):
    # Iterate in display order. Plane positions fold each vertical strip twice.
    w, h = image.shape[1], min(8, image.shape[0]-y0)
    local = np.zeros(4, dtype=np.int32)
    for dy in range(h):
        y = y0+dy
        for x in range(w):
            col = x//8
            span = min(8, w-col*8)
            row = h-1-dy if col & 1 else dy
            step = span-1-x%8 if dy & 1 else x%8
            n = col*8*h + row*span + step
            mode = int(selectors[col])
            matrix = UNMIX[mode//2] if encode else MIX[mode//2]
            if not encode:
                for c in range(3):
                    local[c] = (matrix[c,0]*int(planes[0,n])+matrix[c,1]*int(planes[1,n])+
                                matrix[c,2]*int(planes[2,n]))
                local[3] = planes[3,n]
            for c in range(4):
                up = int(image[y-1,x,c]) if y else 0
                left = int(image[y,x-1,c]) if x else 0
                if mode & 1:
                    predictor = (left+up+1)//2
                else:
                    diagonal = int(image[y-1,x-1,c]) if x and y else 0
                    predictor = min(max(left,up),max(min(left,up),left+up-diagonal))
                if encode:
                    local[c] = int(image[y,x,c])-predictor
                else:
                    image[y,x,c] = (local[c]+predictor)&255
            if encode:
                for c in range(3):
                    planes[c,n] = (matrix[c,0]*local[0]+matrix[c,1]*local[1]+matrix[c,2]*local[2])&255
                planes[3,n] = local[3]&255


def split(raw, *, planes=4):
    require(type(planes) is int and planes in (3, 4) and type(raw) is bytes
            and 31 <= len(raw) <= 128*1024**2
            and raw.startswith(RGB_HEADER if planes == 3 else HEADER),
            'Expected the selected raw TLG6 channel layout.')
    w,h,cap,size = unpack_from('<4I', raw, 15)
    require(0 < w <= 8192 and 0 < h <= 32768 and w*h <= 16777216, 'TLG6 geometry outside bounds.')
    nx,ny = (w+7)//8,(h+7)//8
    require(0 < size <= min(2*nx*ny+1,len(raw)-31) and 0 < cap <= w*8*52+64, 'Invalid TLG6 section size.')
    slide = Slide()
    slide.history[:] = bytes((i if pos<4 else j) for i in range(32) for j in range(16) for pos in range(8))
    modes = slide.expand(raw[31:31+size], nx*ny)
    require(max(modes) < 32, 'Unknown TLG6 predictor.')
    return w,h,cap,31+size,np.frombuffer(modes, np.uint8).reshape((ny,nx))


def decode(raw, *, planes=4):
    w,h,cap,ptr,modes = split(raw, planes=planes)
    image = np.empty((h,w,4), np.uint8)
    longest = 0
    for j,row in enumerate(modes):
        y = j*8
        channels = np.empty((4,w*min(8,h-y)), np.uint8)
        # The color transform is independent of the fourth channel. Supply
        # zero alpha residuals to the shared kernel for opaque RGB inputs.
        if planes == 3:
            channels[3].fill(0)
        for channel in channels[:planes]:
            require(ptr+4 <= len(raw), 'Truncated TLG6 plane.')
            length, = unpack_from('<I', raw, ptr)
            ptr += 4
            count = (length+7)//8
            require(1 <= length <= cap and count <= len(raw)-ptr, 'Invalid TLG6 bit count.')
            longest = max(longest,length)
            data = np.frombuffer(raw[ptr:ptr+count]+bytes(4), np.uint8)
            require(unpack_plane(data,length,channel), 'Invalid Rice stream in TLG6.')
            ptr += count
        transform(image,y,row,channels,False)
    require(ptr == len(raw) and longest == cap, 'Trailing TLG6 data or inconsistent bit length.')
    if planes == 3:
        image[:, :, 3] = 255
    return image


@njit(nogil=True, boundscheck=True)
def write_bits(dest, at, value, width):
    while width:
        shift = at % 8
        used = min(8-shift, width)
        dest[at//8] |= (value & ((1 << used)-1)) << shift
        at += used
        width -= used
        value >>= used
    return at


@njit(nogil=True, boundscheck=True)
def pack_plane(channel):
    n = len(channel)
    data = np.zeros(7*n+8, np.uint8)
    data[0] = int(channel[0] != 0)
    pos = 1
    i = 0
    phase = 3
    total = 0
    while i < n:
        empty = channel[i] == 0
        stop = i+1
        while stop < n and (channel[stop] == 0) == empty:
            stop += 1
        length = stop-i
        depth = 0
        while length >> (depth+1):
            depth += 1
        pos = write_bits(data,pos+depth,1,1)
        pos = write_bits(data,pos,length,depth)
        if empty:
            i = stop
            continue
        while i < stop:
            sample = int(channel[i]) & 255
            mapped = 2*sample-1 if sample < 128 else 2*(255-sample)
            width = int(K[phase,total])
            quotient = mapped >> width
            boundary = (pos//8+4)*8
            if pos+quotient >= boundary:
                pos = write_bits(data,boundary,quotient,8)
            else:
                pos = write_bits(data,pos+quotient,1,1)
            pos = write_bits(data,pos,mapped,width)
            total += mapped//2
            phase -= 1
            if phase < 0:
                phase = 3
                total //= 2
            i += 1
    return pos,data[:(pos+7)//8]


def encode(raw, original, changed, *, planes=4):
    """Reuse the exact filter table and every unaffected strip and channel."""
    w,h,_,at,modes = split(raw, planes=planes)
    require(original.shape == changed.shape == (h,w,4) and original.dtype == changed.dtype == np.uint8,
            'Invalid TLG6 replacement.')
    if planes == 3:
        require(np.all(original[:, :, 3] == 255) and np.all(changed[:, :, 3] == 255),
                'RGB TLG6 cannot store transparency.')
    output = bytearray(raw[:at])
    longest = 0
    for j,row in enumerate(modes):
        y = 8*j
        first = max(0,y-1)
        update = not np.array_equal(original[first:y+8],changed[first:y+8])
        if update:
            channels = np.empty((4,w*min(8,h-y)), np.uint8)
            transform(changed,y,row,channels,True)
        for c in range(planes):
            length, = unpack_from('<I',raw,at)
            end = at + 4 + (length+7)//8
            if update and (c < 3 or not np.array_equal(original[first:y+8,:,3],changed[first:y+8,:,3])):
                length, compressed = pack_plane(channels[c])
                output.extend(pack('<I', length))
                output.extend(compressed.tobytes())
            else:
                output.extend(raw[at:end])
            at = end
            longest = max(longest,length)
        require(len(output) <= 128*1024**2, 'TLG6 output exceeds the member limit.')
    output[23:27] = pack('<I',longest)
    result = bytes(output)
    require(at == len(raw) and np.array_equal(decode(result, planes=planes),changed),'Reopened TLG6 pixels differ.')
    return result
