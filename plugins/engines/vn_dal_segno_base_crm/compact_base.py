# SPDX-License-Identifier: GPL-3.0-only
"""Fit qualified short CRM files with the edition's native vertical predictor."""

from collections.abc import Mapping
from io import BytesIO
from struct import pack_into
from zlib import compressobj

from PIL import Image, ImageChops
from plugins.vn_circus_crx.dal_segno_crm_image import MAX_FRAME_BYTES, WRAPPER, decode_native, setup_image, unwrap
from plugins.vn_circus_crx.ending_pck import aliases, read, size
from plugins.vn_circus_crx.rowops import horizontal_delta
from plugins.vn_dal_segno_shared_crm.alias_archive import reject

from .shared_base import SharedBaseArchive


SHORT_GRAPHS = frozenset({
    '982071f610044dca1564573ec2ae6e48159eef228162066e66406b8e7dbe149a',
    'c8ccc8660f472a5c6deba6bdddef1609e63eabc9b3a06d01f089d845fd2158ee',
})
BLOCK = 64 * 1024
ALPHA = bytes(255 - i for i in range(256))


def transport_fits(original, target):
    return BLOCK <= min(original, target) and (target if target < 2 * BLOCK else BLOCK + target % BLOCK) <= original


def vertical(raster, check):
    state, rect = setup_image(raster, 0)
    pixels = decode_native(state, 0, check)
    compressor = compressobj(8)
    previous = None
    width = 4 * state.width
    output = bytearray(raster[:44])
    for at in range(0, len(pixels), width):
        check()
        rgba = pixels[at:at + width]
        planar = bytearray(width)
        planar[0::4], planar[1::4], planar[2::4], planar[3::4] = (
            bytes(rgba[3::4]).translate(ALPHA), rgba[2::4], rgba[1::4], rgba[0::4])
        if previous is None:
            line = b'\0' + horizontal_delta(planar, 4, check, reject)
        else:
            with Image.frombytes('L', (width, 1), bytes(planar)) as current, Image.frombytes('L', (width, 1), previous) as last:
                with ImageChops.subtract_modulo(current, last) as difference:
                    line = b'\1' + difference.tobytes()
        previous = bytes(planar)
        output.extend(compressor.compress(line))
    output.extend(compressor.flush())
    output.extend(bytes(2))
    pack_into('<I', output, 40, len(output) - 44)
    encoded = bytes(output)
    decoded, layout = setup_image(encoded, 0)
    if layout != rect or decode_native(decoded, 0, check) != pixels:
        reject('verify', 'The short Dal Segno sprite did not reopen with the exact requested pixels')
    return encoded


class CompactSharedBaseArchive(SharedBaseArchive):
    def rebuild(self, source, index, replacements, output, config):
        if config.get('graph') not in SHORT_GRAPHS or not replacements or not isinstance(replacements, Mapping):
            return super().rebuild(source, index, replacements, output, config)
        if aliases(source, output) or size(output):
            reject('stream', 'Sprite rebuild requires independent streams and an empty destination')
        baseline = self.current(source, index, config)
        original_size = size(source)
        proposed = original_size
        prepared = {}
        for key, replacement in replacements.items():
            member = baseline.member(key)
            if not member.state or aliases(replacement, source) or aliases(replacement, output):
                reject('variant', 'The replacement is not an independently editable sprite')
            length = size(replacement)
            if length > MAX_FRAME_BYTES:
                reject('limit', 'Native sprite payload exceeds its bounded view')
            raster, delta = unwrap(read(replacement, 0, length))
            stock, _ = unwrap(self.member_bytes(source, baseline, member))
            if delta or raster[:40] != stock[:40]:
                reject('layout', 'The base sprite descriptor or delta binding changed')
            proposed += len(raster) - len(stock)
            prepared[key] = raster
        if transport_fits(original_size, proposed):
            return super().rebuild(source, baseline, replacements, output, config)

        adjusted = {}
        for key, raster in prepared.items():
            packed = vertical(raster, self.check)
            if len(packed) < len(raster):
                proposed += len(packed) - len(raster)
                raster = packed
            adjusted[key] = BytesIO(WRAPPER.pack(b'DSC1', len(raster), 0) + raster)
        if not transport_fits(original_size, proposed):
            return super().rebuild(source, baseline, replacements, output, config)
        return super().rebuild(source, baseline, adjusted, output, config)
