# SPDX-License-Identifier: GPL-3.0-only
"""Edit native DDS projections while retaining unrelated compressed blocks."""

from collections.abc import Mapping
from io import BytesIO

from PIL import Image, ImageChops

from scriptneko.sdk import GameAssetError, ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png
from . import dds_surfaces as dds, texture_blocks


TILE = 1024
SINGLE_FRAME_PIXELS = 4_000_000
FACES = ('px', 'nx', 'py', 'ny', 'pz', 'nz')


def surface_views(surface, cube):
    label = (FACES[surface.face] + '-') if cube else ''
    label += f'mip-{surface.level}'
    if surface.width * surface.height <= SINGLE_FRAME_PIXELS:
        yield label, (0, 0, surface.width, surface.height)
        return
    for y in range(0, surface.height, TILE):
        for x in range(0, surface.width, TILE):
            yield f'{label}-{x}-{y}', (x, y, min(x + TILE, surface.width), min(y + TILE, surface.height))


def view_image(raw, family, surface):
    pixels = raw[surface.offset:surface.offset + surface.length]
    with Image.open(BytesIO(dds.standalone(raw, family, surface, pixels)), formats=['DDS']) as image:
        return image.convert('RGBA')


def repeated_block(image, x, y):
    right, bottom = min(x + 4, image.width), min(y + 4, image.height)
    with image.crop((x, y, right, bottom)) as block:
        raw = block.tobytes()
    if (right - x, bottom - y) == (4, 4):
        return raw
    stride = (right - x) * 4
    lines = [raw[i:i + stride] + raw[i + stride - 4:i + stride] * (4 - stride // 4)
             for i in range(0, len(raw), stride)]
    return b''.join(lines + [lines[-1]] * (4 - len(lines)))


def apply_compressed(result, surface, family, original, desired):
    with ImageChops.difference(original, desired) as difference:
        bounds = difference.getbbox(alpha_only=False)
    if bounds is None:
        return
    x0, y0, x1, y1 = bounds
    stride = (surface.width + 3) // 4
    length = dds.BLOCK_BYTES[family]
    compress = texture_blocks.ENCODERS[family]
    for y in range(y0 // 4 * 4, y1, 4):
        for x in range(x0 // 4 * 4, x1, 4):
            pixels = repeated_block(desired, x, y)
            if repeated_block(original, x, y) == pixels:
                continue
            offset = surface.offset + (y // 4 * stride + x // 4) * length
            result[offset:offset + length] = compress(pixels)


def apply_surface(result, surface, family, original, desired):
    if family == dds.RGBA:
        result[surface.offset:surface.offset + surface.length] = desired.tobytes()
    else:
        apply_compressed(result, surface, family, original, desired)


def propagate_mips(result, raw, family, levels, source, desired):
    with ImageChops.difference(source, desired) as difference:
        bounds = difference.getbbox(alpha_only=False)
    if bounds is None:
        return
    x0, y0, x1, y1 = bounds
    for level in levels:
        w, h = level.width, level.height
        box = (x0 * w // source.width, y0 * h // source.height,
               (x1 * w + source.width - 1) // source.width, (y1 * h + source.height - 1) // source.height)
        with view_image(raw, family, level) as before, before.copy() as after:
            with desired.resize((w, h), Image.Resampling.BOX) as generated, generated.crop(box) as tile:
                if family == dds.BC1:
                    with tile.getchannel('A') as alpha, alpha.point(lambda value: 255 if value >= 128 else 0) as binary:
                        tile.putalpha(binary)
                after.paste(tile, box[:2])
            apply_surface(result, level, family, before, after)


class FalcomDds:
    codec_id = 'vn_falcom_trails:dds-base-mips'
    version = '1.0.0'
    api_version = 1
    can_write = True
    parallel_decode = True

    def validate_config(self, config):
        if (not isinstance(config, Mapping) or set(config) != {'variant', 'levels'}
                or config['variant'] != 'falcom-pc-dds-v1' or config['levels'] not in ('all', 'base', 'base-propagate')):
            raise GameAssetError('config', 'Select a witnessed Falcom DDS projection')

    def selected(self, raw, config):
        self.validate_config(config)
        family, surfaces = dds.layout(raw[:148], len(raw))
        cube = bool(surfaces[-1].face)
        if config['levels'] in ('base', 'base-propagate'):
            surfaces = [surface for surface in surfaces if surface.level == 0]
        return family, cube, surfaces

    def decode(self, raw, config):
        try:
            family, cube, surfaces = self.selected(raw, config)
            frames = []
            for surface in surfaces:
                with view_image(raw, family, surface) as image:
                    for label, box in surface_views(surface, cube):
                        with image.crop(box) as frame:
                            png = encode_rgba_png(frame.width, frame.height, frame.tobytes())
                            frames.append(ImageFrame(label, png, frame.width, frame.height))
            return ImageDocument(self.codec_id, raw, tuple(frames))
        except GameAssetError:
            raise
        except (ValueError, OSError) as error:
            raise GameAssetError('image', 'Not a supported plain Falcom DDS texture') from error

    def encode(self, document, replacements, config):
        if type(document) is not ImageDocument or document.codec_id != self.codec_id or not isinstance(replacements, Mapping):
            raise GameAssetError('contract', 'Expected a Falcom DDS texture and known preview frames')
        try:
            family, cube, surfaces = self.selected(document.raw, config)
            frames = {frame.frame_id: frame for frame in document.frames}
            if not set(replacements) <= set(frames):
                raise GameAssetError('frame', 'Replacement references an unknown Falcom texture view')
            edited = {key: png for key, png in replacements.items() if png != frames[key].png}
            if not edited:
                return document.raw
            result = bytearray(document.raw)
            lower = ()
            if config['levels'] == 'base-propagate':
                _family, all_surfaces = dds.layout(document.raw[:148], len(document.raw))
                lower = tuple(s for s in all_surfaces if s.level)
            for surface in surfaces:
                views = [(name, box) for name, box in surface_views(surface, cube) if name in edited]
                if not views:
                    continue
                with view_image(document.raw, family, surface) as source, source.copy() as desired:
                    for name, box in views:
                        width, height, raw = decode_png_rgba(edited.pop(name))
                        if (width, height) != (box[2] - box[0], box[3] - box[1]):
                            raise GameAssetError('bounds', 'DDS edits must retain their exact native view size')
                        with Image.frombytes('RGBA', (width, height), raw) as replacement:
                            desired.paste(replacement, box[:2])
                    apply_surface(result, surface, family, source, desired)
                    if lower:
                        propagate_mips(result, document.raw, family,
                                       (level for level in lower if level.face == surface.face), source, desired)
            if edited:
                raise GameAssetError('frame', 'Replacement did not match the selected DDS projection')
            return bytes(result)
        except GameAssetError:
            raise
        except (ValueError, OSError) as error:
            raise GameAssetError('image', str(error) if isinstance(error, ValueError) else 'DDS encode failed') from error
