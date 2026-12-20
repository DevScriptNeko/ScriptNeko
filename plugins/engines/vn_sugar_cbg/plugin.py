# SPDX-License-Identifier: GPL-3.0-only
"""Sugar*Style CBG2 colour and opacity. Retain the native version and quantizers."""
from collections.abc import Mapping
from struct import unpack_from, pack_into
import numpy as np
from hashlib import sha256
from plugins.vn_bgi.cbg_archive import BgiArc20Cbg1Codec
from plugins.vn_bgi.wonderful import ImageArc
from plugins.vn_bgi.archive import _fail, _same_file, _write
from scriptneko.sdk import ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png
from plugins.vn_bgi.cbg1 import MAGIC, MAX_BYTES, MAX_PIXELS, _integer
from plugins.vn_bgi.cbg2_alpha import write_alpha
from plugins.vn_bgi.wonderful_cbg2 import native
from plugins.vn_bgi.wonderful_bgr24_image import Bgr24Editor, CONFIG as BGR
from plugins.vn_bgi.wonderful_bgr24_stream import require, inspect

CONFIG = {'variant': 'steam-1540220-cbg2'}
RGB = Bgr24Editor()


def geometry(data):
    require(type(data) is bytes and 180 <= len(data) <= MAX_BYTES and data[:16] == MAGIC
            and data[46:48] == b'\x02\0', 'Expected CBG2.')
    w, h, depth = unpack_from('<HHI', data, 16)
    require(0 < w <= 8192 and 0 < h <= 8192 and ((w+7)&-8)*((h+7)&-8) <= MAX_PIXELS
            and depth in (24, 32), 'Unsupported CBG2 layout.')
    return w, h, depth


def end_pointer(data, height):
    pos = 180
    for _ in range(192):
        _, pos = _integer(data, pos)
    pos += ((height+7)//8)*4
    require(pos+4 < len(data), 'Missing row index.')
    return pos


def colour_view(data, h):
    ptr = end_pointer(data, h)
    end = 180 + unpack_from('<I', data, ptr)[0]
    require(ptr+4 < end <= len(data)-4, 'Invalid alpha boundary.')
    # The last scanline of a 32-bit stream sees a lookahead byte.
    # A synthetic zero keeps the independent BGR decoder inside the colour slice.
    view = bytearray(data[:end])
    pack_into('<I', view, 20, 24)
    pack_into('<i', view, ptr, -1)
    return bytes(view) + b'\0', data[end:]


def pixels(data):
    w, h, depth = geometry(data)
    require(depth == 32, 'An alpha plane is required.')
    pw, ph, rgba = native(data, padded=True, singleton_ac=True)
    require((pw, ph) == ((w+7)&-8, (h+7)&-8), 'Unexpected coded geometry.')
    return np.frombuffer(rgba, np.uint8).reshape(ph, pw, 4)


class Image:
    api_version, version, can_write, parallel_decode = 1, '1.0.0', True, True
    codec_id = 'vn_sugar_cbg:cbg2'

    @staticmethod
    def validate_config(config):
        require(isinstance(config, Mapping) and dict(config) == CONFIG, 'Select Sugar*Style CBG2.')

    def decode(self, raw, config):
        self.validate_config(config)
        w, h, depth = geometry(raw)
        if depth == 24:
            frames = RGB.decode(raw, BGR).frames
        else:
            frames = (ImageFrame('image', encode_rgba_png(w, h, pixels(raw)[:h, :w].tobytes()), w, h),)
        return ImageDocument(self.codec_id, raw, frames)

    def encode(self, document, replacements, config):
        self.validate_config(config)
        require(type(document) is ImageDocument and document.codec_id == self.codec_id
                and isinstance(replacements, Mapping) and set(replacements) <= {'image'}, 'Invalid frame selection.')
        data = document.raw
        w, h, depth = geometry(data)
        if not replacements:
            return data
        if depth == 24:
            return RGB.encode(RGB.decode(data, BGR), replacements, BGR)
        nw, nh, requested = decode_png_rgba(replacements['image'])
        require((w, h) == (nw, nh), 'Image dimensions changed.')
        stock = pixels(data)
        target = stock.copy()
        target[:h, :w] = np.frombuffer(requested, np.uint8).reshape(h, w, 4)
        if np.array_equal(target, stock):
            return data
        view, tail = colour_view(data, h)
        if not np.array_equal(stock[:, :, 3], target[:, :, 3]):
            tail = write_alpha(target[:, :, 3].tobytes(), lambda: None)
        if np.array_equal(stock[:, :, :3], target[:, :, :3]):
            result = data[:len(view)-1] + tail
            require(np.array_equal(pixels(result), target), 'Opacity check failed.')
            return result
        rgb = RGB.decode(view, BGR)
        opaque = target[:h, :w].copy()
        opaque[:, :, 3] = 255
        require(decode_png_rgba(rgb.frames[0].png)[2][3::4] == b'\xff'*(w*h), 'Expected RGB.')
        source = np.frombuffer(decode_png_rgba(rgb.frames[0].png)[2], np.uint8).reshape(h, w, 4)
        require(np.array_equal(source[:, :, :3], stock[:h, :w, :3]), 'Independent colour readers disagree.')
        packed = RGB.encode(rgb, {'image': encode_rgba_png(w, h, opaque.tobytes())}, BGR)
        checked = inspect(packed)
        result = bytearray(packed)
        pack_into('<I', result, 20, 32)
        pack_into('<I', result, end_pointer(packed, h), len(result)-180)
        result = bytes(result) + tail
        require(result[:180] == data[:180] and (checked.width, checked.height) == (w, h), 'Metadata changed.')
        after = pixels(result)
        expected = decode_png_rgba(RGB.decode(packed, BGR).frames[0].png)[2]
        native_rgb = np.frombuffer(expected, np.uint8).reshape(h, w, 4)
        require(np.array_equal(after[:h, :w, :3], native_rgb[:, :, :3])
                and np.array_equal(after[:, :, 3], target[:, :, 3])
                and np.array_equal(after[h:], stock[h:]) and np.array_equal(after[:, w:], stock[:, w:]),
                'Reopened pixels or padding changed outside the selected blocks.')
        return result



class CheckedBatch:
    """Check the directory once per batch and verify the data across all callbacks."""
    batch_read_api_version = 1

    def _digest(self, source, member, output=None):
        digest = sha256()
        self._plain(source, member.state.offset, member.size)
        for block in self._blocks(source, member.state.offset, member.size):
            digest.update(block)
            if output is not None:
                _write(output, block)
        return digest.digest()

    def read_members(self, source, index, keys, open_output, config):
        state = self._checked(source, index, config)
        lookup = {m.key: m for m in state.members}
        if (type(keys) is not tuple or len(keys) > len(lookup) or not callable(open_output)
                or any(type(k) is not str or k not in lookup for k in keys) or len(set(keys)) != len(keys)):
            _fail('members', 'Expected unique, inspected CBG member keys.')
        original = dict(config)
        before = {k: self._digest(source, lookup[k]) for k in keys}
        try:
            for k in keys:
                with open_output(k) as target:
                    if _same_file(source, target):
                        _fail('stream', 'CBG output must differ from the input.')
                    _write(target, b'')
                    if self._digest(source, lookup[k], target) != before[k]:
                        _fail('conflict', 'CBG changed during output.')
            if any(self._digest(source, lookup[k]) != before[k] for k in keys):
                _fail('conflict', 'CBG changed during a batch callback.')
        finally:
            if dict(config) != original:
                _fail('conflict', 'CBG configuration changed during output.')
            self._checked(source, index, config)


class Batch1(CheckedBatch, BgiArc20Cbg1Codec):
    codec_id = 'vn_sugar_cbg:arc1'


class Batch2(CheckedBatch, ImageArc):
    codec_id = 'vn_sugar_cbg:arc2'


def setup(context):
    context.register_image_codec(Image())
    context.register_archive_codec(Batch1())
    context.register_archive_codec(Batch2())
