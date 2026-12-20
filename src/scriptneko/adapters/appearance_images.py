"""Public decorative rasters, stripped and bounded before atomic publication."""
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock

from PIL import Image, ImageOps

from scriptneko.paths import within
from scriptneko.services.edits import EditError
from scriptneko.services.projects import ProjectError
from .image_validation import check_dimensions, decoder_slot, validate_upload

MAX_BYTES = 8 * 1024 * 1024
MAX_ASSETS = 128
MAX_STORED_BYTES = 64 * 1024 * 1024


class AppearanceImages:
    def __init__(self, root):
        self.root = Path(root)
        self.lock = Lock()

    def path(self, identity, *, suffix=None):
        import re
        if not isinstance(identity, str) or not re.fullmatch('[0-9a-f]{64}', identity):
            raise ProjectError('not_found', 'Appearance image unavailable')
        # Validate both the directory and asset against junctions and symlinks.
        # Historical public .jpg URLs also resolve newer transparent PNG bytes.
        if suffix is None:
            png = within(self.root.parent, self.root.name, identity + '.png')
            if png.is_file():
                return png
            suffix = '.jpg'
        if suffix not in ('.jpg', '.png'):
            raise ProjectError('invalid', 'Unsupported normalized appearance image')
        return within(self.root.parent, self.root.name, identity + suffix)

    def available(self, identity):
        return identity is None or self.path(identity).is_file()

    def upload(self, stream):
        data = stream.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise ProjectError('too_large', 'Appearance image exceeds 8 MiB')
        try:
            # File names, MIME declarations and uploaded metadata are untrusted.
            mime = validate_upload(data)
            if mime not in ('image/jpeg', 'image/png', 'image/webp'):
                raise ProjectError('invalid', 'Use a JPEG, PNG or WEBP image')
            with decoder_slot(), Image.open(BytesIO(data)) as image:
                check_dimensions(image)
                if getattr(image, 'n_frames', 1) != 1:
                    raise ProjectError('invalid', 'Use a static appearance image')
                with ImageOps.exif_transpose(image) as oriented:
                    with oriented.convert('RGBA') as pixels:
                        pixels.thumbnail((1920, 1920), Image.Resampling.LANCZOS)
                        # Conversion can retain private EXIF/XMP/ICC metadata.
                        # Save only decoded pixels, preserving real transparency.
                        pixels.info.clear()
                        with pixels.getchannel('A') as alpha:
                            transparent = alpha.getextrema()[0] < 255
                        with BytesIO() as output:
                            if transparent:
                                pixels.save(output, 'PNG')
                            else:
                                with pixels.convert('RGB') as opaque:
                                    opaque.save(output, 'JPEG', quality=88, optimize=True)
                            encoded = output.getvalue()
                        width, height = pixels.size
        except EditError as error:
            raise ProjectError(error.code, str(error)) from error
        except (OSError, ValueError, SyntaxError) as error:
            raise ProjectError('invalid', 'Appearance image cannot be decoded') from error
        identity = sha256(encoded).hexdigest()
        self.publish_validated({identity: encoded})
        return {'success': True, 'id': identity, 'width': width, 'height': height}

    def publish_validated(self, payloads):
        """Publish decoded, metadata-free rasters as one bounded, deduplicated batch.

        Upload and the data-only archive validator are the only callers. Capacity
        is checked for the whole batch, and a failed publication rolls back only
        new files. Existing, potentially referenced rasters are never removed.
        """
        with self.lock:
            targets = {}
            for identity, encoded in payloads.items():
                if len(encoded) > MAX_BYTES or sha256(encoded).hexdigest() != identity:
                    raise ProjectError('invalid', 'Appearance image publication requires validated bytes')
                suffix = '.png' if encoded.startswith(b'\x89PNG\r\n\x1a\n') else '.jpg'
                if suffix == '.jpg' and not encoded.startswith(b'\xff\xd8'):
                    raise ProjectError('invalid', 'Unsupported normalized appearance image')
                targets[identity] = self.path(identity, suffix=suffix)
            pending = {identity: target for identity, target in targets.items() if not target.is_file()}
            if pending:
                self.root.mkdir(parents=True, exist_ok=True)
                files = [*self.root.glob('*.jpg'), *self.root.glob('*.png')]
                if (len(files) + len(pending) > MAX_ASSETS
                        or sum(item.stat().st_size for item in files)
                        + sum(len(payloads[identity]) for identity in pending) > MAX_STORED_BYTES):
                    raise ProjectError('too_large', 'Appearance image storage limit reached')
                temporaries, published = {}, []
                try:
                    for identity in pending:
                        with NamedTemporaryFile(dir=self.root, suffix='.part', delete=False) as output:
                            temporaries[identity] = Path(output.name)
                            output.write(payloads[identity])
                            output.flush()
                            os.fsync(output.fileno())
                    for identity, target in pending.items():
                        os.replace(temporaries[identity], target)
                        published.append(target)
                except BaseException:
                    for target in published:
                        target.unlink(missing_ok=True)
                    raise
                finally:
                    for temporary in temporaries.values():
                        temporary.unlink(missing_ok=True)
