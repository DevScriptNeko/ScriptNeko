# SPDX-License-Identifier: GPL-3.0-only
"""Shared image decoding policy for uploads and explicit image adoption."""
from contextlib import contextmanager
from io import BytesIO
from threading import BoundedSemaphore

from PIL import Image

from scriptneko.services.edits import EditError

EXTENSIONS = ('.png', '.jpg', '.jpeg', '.webp', '.gif')
FORMATS = ('PNG', 'JPEG', 'WEBP', 'GIF')
MAX_EDGE = 8192
MAX_PIXELS = 16_000_000
MAX_FRAMES = 100
MAX_TOTAL_PIXELS = 64_000_000
_decoders = BoundedSemaphore(2)
# Interactive uploads keep both original slots. Native work has its own
# process-wide ceiling in addition to the per-import, RAM-aware worker cap.
_native_decoders = BoundedSemaphore(8)


def image_type(data):
    """Cheap MIME sniff for bounded stored reads; not full image validation."""
    if data.startswith(b'\x89PNG\r\n\x1a\n'):
        return 'image/png'
    if data.startswith(b'\xff\xd8\xff'):
        return 'image/jpeg'
    if data.startswith((b'GIF87a', b'GIF89a')):
        return 'image/gif'
    if data[:4] == b'RIFF' and data[8:12] == b'WEBP':
        return 'image/webp'
    return None


def check_dimensions(image):
    """Enforce the shared pixel budget before allocating decoded image pixels."""
    width, height = image.size
    if width < 1 or height < 1:
        raise EditError('invalid', 'Invalid image dimensions')
    if max(width, height) > MAX_EDGE or width * height > MAX_PIXELS:
        raise EditError('too_large', 'Image exceeds 8192 pixels per side or 16 million pixels')
    return width * height


@contextmanager
def decoder_slot(*, _native=False):
    """Share the bounded decode pool between validation and image derivatives."""
    slots = _native_decoders if _native else _decoders
    if not slots.acquire(timeout=2):
        raise EditError('unavailable', 'Image processing busy; try again')
    try:
        yield
    finally:
        slots.release()


def validate_upload(data, *, _native=False, _graphic=False):
    """Decode each frame with budgets before publishing; return authoritative MIME.

    For a project graphic, allow only a single PNG or JPEG frame and return
    (MIME, width, height) from the validated bytes. The native flag selects
    the decoder pool independently of this policy.

    Call only after the surface's byte limit and access check, outside a DB write
    transaction. Do not normalize/re-encode: attachment retry binds original bytes.
    """
    mime = image_type(data)
    if mime is None:
        raise EditError('invalid', 'Expected a PNG, JPEG, WEBP or GIF image')
    with decoder_slot(_native=_native):
        return _validate(data, mime, graphic=_graphic)


def _validate(data, mime, *, graphic):
    formats = ('PNG', 'JPEG') if graphic else FORMATS
    try:
        with Image.open(BytesIO(data), formats=formats) as image:
            check_dimensions(image)
            if graphic and (getattr(image, 'is_animated', False) or getattr(image, 'n_frames', 1) != 1):
                raise EditError('invalid', 'Animated PNG is not a localization asset')
            size = image.size
            image.verify()  # Includes PNG chunk CRCs, which pixel loading alone omits.
        # verify() consumes parser state; reopen for actual pixel decompression.
        with Image.open(BytesIO(data), formats=formats) as image:
            expected = {'PNG': 'image/png', 'JPEG': 'image/jpeg', 'WEBP': 'image/webp', 'GIF': 'image/gif'}
            if expected.get(image.format) != mime:
                raise EditError('invalid', 'Image format does not match its signature')
            total = 0
            frame = 0
            while True:
                # Avoid n_frames: some decoders scan the entire animation to count it.
                try:
                    image.seek(frame)
                except EOFError:
                    break
                total += check_dimensions(image)
                if frame >= MAX_FRAMES or total > MAX_TOTAL_PIXELS:
                    raise EditError('too_large', 'Animation exceeds 100 frames or 64 million total pixels')
                image.load()
                frame += 1
        return (mime, *size) if graphic else mime
    except Image.DecompressionBombError as error:
        raise EditError('too_large', 'Image dimensions exceed the decoder limit') from error
    except (OSError, ValueError, SyntaxError, EOFError) as error:
        if isinstance(error, EditError):
            raise
        raise EditError('invalid', 'Image is damaged or cannot be decoded') from error
