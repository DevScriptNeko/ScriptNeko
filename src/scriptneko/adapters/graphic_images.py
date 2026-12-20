# SPDX-License-Identifier: GPL-3.0-only
"""PNG/JPEG graphics intake and disposable authorized derivatives; no database."""
from hashlib import sha256
from pathlib import PurePath

from scriptneko.domain.project_graphics import MAX_FILE_BYTES, text
from scriptneko.services.edits import EditError
from .image_validation import image_type, validate_upload


class GraphicImages:
    def __init__(self, derivatives):
        self.derivatives = derivatives

    @staticmethod
    def editable(content,*,size=None):
        from .editable_images import prepare_editable_image
        return prepare_editable_image(content,size=size)

    def prepare(self, stream, filename, *, warm_thumbnail=True, _validated=None, _expected_size=None):
        filename = text(filename, 'filename', 255, required=True)
        if any(char in filename for char in ('/', '\\', '\r', '\n')):
            raise EditError('invalid', 'Supply an image filename without a path')
        suffix = PurePath(filename).suffix.lower()
        expected = {'.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg'}.get(suffix)
        if expected is None or stream is None:
            raise EditError('invalid', 'Only PNG and JPEG graphics are supported')
        # A regular staged file has a preflight size. Avoid requesting a 32 MiB
        # buffer per small file on Windows. The extra byte detects growth.
        if _expected_size is not None and (type(_expected_size) is not int or not 0 < _expected_size <= MAX_FILE_BYTES):
            raise EditError('too_large', 'A graphic must contain 1 byte to 32 MiB')
        try:
            data = stream.read((_expected_size or MAX_FILE_BYTES) + 1)
        except OSError:
            raise EditError('unavailable', 'Could not read graphic upload') from None
        if type(data) is not bytes or not 0 < len(data) <= MAX_FILE_BYTES:
            raise EditError('too_large', 'A graphic must contain 1 byte to 32 MiB')
        if _expected_size is not None and len(data) != _expected_size:
            raise EditError('conflict', 'Staged graphic changed before validation')
        if image_type(data) != expected:
            raise EditError('invalid', 'Image extension and signature must match')
        # A native publication may have thousands of identical PNGs. Only
        # remember metadata of bytes fully decoded by this invocation's workers.
        # Always read, bound and hash the actual file, never trust a manifest key.
        digest = sha256(data).hexdigest()
        key = (digest, expected, len(data))
        native = _validated is not None and not warm_thumbnail
        cached = _validated.get(key) if native else None
        if cached is not None:
            width, height = cached
            return dict(content=data, filename=filename, mime=expected, size=len(data),
                        sha256=digest, width=width, height=height)
        mime, width, height = validate_upload(data, _native=native, _graphic=True)
        if native:
            _validated[key] = (width, height)
        if warm_thumbnail:
            self.derivatives.thumbnail(data, 'graphic-thumbnail', validated=True)
        return dict(content=data, filename=filename, mime=mime, size=len(data),
                    sha256=digest, width=width, height=height)

    def render(self, data, representation):
        if representation == 'download':
            return data, image_type(data), sha256(data).hexdigest()
        profiles = {'thumbnail': 'graphic-thumbnail', 'preview': 'graphic-preview'}
        if representation not in profiles:
            raise EditError('invalid', 'Unknown graphic image representation')
        return self.derivatives.thumbnail(data, profiles[representation])
