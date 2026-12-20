# SPDX-License-Identifier: GPL-3.0-only
"""Admit inert, bounded page-image layers for the optional native devbook source."""

from contextlib import contextmanager
from io import BytesIO
from pathlib import Path
import re
import struct
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZIP_DEFLATED, ZIP_STORED, ZipFile

from PIL import Image, ImageChops

from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_patches.reader import hash_stream
from scriptneko.game_library.paths import open_readonly

from .game_patch_cinderella_compact import checked_copy
from .game_patch_sekimeiya_media import ARCHIVE_PINS, DISPLAY_PROFILE, STILL_LOADERS, STILL_PROFILE


PROFILE = ('profile_sekimeiya_tips:windows-steam-1432500-en-optional-printable-devbook', '1.10.0')
FILE = 'DevelopmentBook.pdf'
STOCK = 14151786, '6f71892deb90122e0df0e45eb73fd1b814e26324c663f168fc7bbfeb48f9afb1'
FOLDER = 'scriptneko-sekimeiya-devbook'
UPLOAD = FOLDER + '/layers.zip'
ENTRY = re.compile(r'(0[1-9]|[1-3][0-9]|4[0-7])-(0|[1-9][0-9]{0,3})-(0|[1-9][0-9]{0,3})\.png')
MAX_ZIP = 8 * 1024**2
MAX_PIXELS = 8 * 1024**2
MAX_PNG = 4 * 1024**2


def identity(profile):
    return profile.get('profile_id'), profile.get('version')


def require(condition, code, message):
    if not condition:
        raise GameAssetError(code, message)


def select(plan, files, lookup):
    rows = [row for row in files if row['path'].split('/')[0].casefold() == FOLDER]
    if not rows:
        return None
    require(len(rows) == 1 and rows[0]['path'] == UPLOAD, 'conflict',
            'Select the exact printable devbook layer ZIP path')
    selected = identity(lookup())
    require(selected in (PROFILE, DISPLAY_PROFILE, STILL_PROFILE), 'lineage', 'Select the optional English printable devbook recipe')
    sources = {row['name']: (row['size'], row['sha256']) for row in plan['files'] if row['name'] == row['path']}
    required = ARCHIVE_PINS | {FILE: STOCK}
    if selected == STILL_PROFILE:
        required = required | STILL_LOADERS
    require(sources == required, 'lineage',
            'Prepared devbook layers require the exact seven captured originals')
    require(0 < rows[0]['size'] <= MAX_ZIP, 'limit', 'Prepared devbook layer ZIP exceeds 8 MiB')
    return rows[0]


def read_layer(raw, left, top, visual):
    if (len(raw) < 33 or raw[:16] != b'\x89PNG\r\n\x1a\n\0\0\0\rIHDR'
            or raw[24:29] != b'\x08\x06\x00\x00\x00'):
        raise ValueError('Use a standard noninterlaced eight-bit RGBA PNG')
    width, height = struct.unpack('>II', raw[16:24])
    if not (0 < width <= visual.PIXELS[0] - left and 0 < height <= visual.PIXELS[1] - top):
        raise ValueError('PNG image lies outside the PDF page')
    with Image.open(BytesIO(raw), formats=('PNG',)) as image:
        if (image.mode != 'RGBA' or image.size != (width, height) or getattr(image, 'n_frames', 1) != 1
                or {'icc_profile', 'gamma', 'chromaticity', 'srgb'} & image.info.keys()):
            raise ValueError('Only flat unprofiled RGBA images are accepted')
        image.load()
        rgb, mask = image.convert('RGB'), image.getchannel('A')
    tones = mask.histogram()
    if not tones[255] or any(tones[1:255]) or ImageChops.multiply(rgb, ImageChops.invert(mask).convert('RGB')).getbbox():
        raise ValueError('PNG transparency must be a nonempty binary mask with zero hidden RGB')
    return visual.VisualChange((left, top, left + width, top + height), rgb, mask)


def layers(path, visual, check):
    found, pixel_count, raw_count = {}, 0, 0
    try:
        with ZipFile(path) as archive:
            entries = archive.infolist()
            if not 1 <= len(entries) <= visual.PAGES:
                raise ValueError('Unexpected PDF page layer count')
            for row in entries:
                check()
                match = ENTRY.fullmatch(row.filename)
                if (not match or row.compress_type not in (ZIP_STORED, ZIP_DEFLATED)
                        or row.flag_bits & 1 or not 0 < row.file_size <= MAX_PNG):
                    raise ValueError('Invalid bounded PDF page layer entry')
                page, left, top = map(int, match.groups())
                raw_count += row.file_size
                if page in found or raw_count > MAX_ZIP:
                    raise ValueError('Use distinct page entries within the layer archive size limit')
                with archive.open(row) as source:
                    raw = source.read(MAX_PNG + 1)
                if len(raw) != row.file_size:
                    raise ValueError('Unexpected page PNG size')
                change = read_layer(raw, left, top, visual)
                pixel_count += change.colors.width * change.colors.height
                if pixel_count > MAX_PIXELS:
                    raise ValueError('PDF page layer pixels exceed the cumulative bound')
                found[page] = change
    except (BadZipFile, OSError, ValueError, SyntaxError, Image.DecompressionBombError) as error:
        raise GameAssetError('invalid', 'Prepared printable devbook layers are malformed or exceed their bounds') from error
    return dict(sorted(found.items()))


@contextmanager
def prepare(profile, plan, outputs, originals, extras, temporary, checkpoint):
    chosen = select(plan, extras, lambda: profile)
    if chosen is None:
        yield outputs, extras
        return
    from . import devbook_pdf_visual as visual
    stock = originals.get(FILE)
    captured = [row for row in outputs if row['name'] == FILE]
    require(isinstance(stock, Path) and len(captured) == 1 and
            (captured[0]['size'], captured[0]['sha256']) == STOCK, 'lineage',
            'The printable devbook must have been captured unchanged at project import')
    with TemporaryDirectory(prefix='sn-devbook-patch-', dir=temporary) as name:
        room = Path(name)
        layer_zip, target = room / 'layers.zip', room / FILE
        proof = {key: chosen[key] for key in ('size', 'sha256')}
        checked_copy(chosen['source'], layer_zip, proof, MAX_ZIP, checkpoint, code='upload_changed')
        changes = layers(layer_zip, visual, checkpoint)
        checkpoint()
        with open_readonly(stock.parent, stock.name, prevent_changes=True, writable_parents=True) as source:
            try:
                visual.write_captured_changes(source, target, changes)
            except ValueError as error:
                raise GameAssetError('source_changed', 'The exact captured printable devbook could not be prepared') from error
        with target.open('rb') as stream:
            pin = hash_stream(stream, STOCK[0] + visual.MAX_APPENDIX, checkpoint)
        rest = [row for row in extras if row is not chosen]
        yield [dict(row, path=target, **pin) if row['name'] == FILE else row for row in outputs], rest
