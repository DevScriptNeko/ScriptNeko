"""A strict data-only ZIP preset: no extraction, CSS, HTML or theme installation."""
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import json
import re
import stat
from zipfile import BadZipFile, ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo

from PIL import Image

from scriptneko.services.appearance_customization import validate_customization
from scriptneko.services.edits import EditError
from scriptneko.services.projects import ProjectError
from .appearance_images import MAX_BYTES
from .image_validation import decoder_slot, validate_upload

FORMAT = 'scriptneko.appearance'
VERSION = 2
MANIFEST = 'appearance.json'
MAX_MANIFEST_BYTES = 16 * 1024
MAX_ARCHIVE_BYTES = 2 * MAX_BYTES + 64 * 1024
MAX_ENTRIES = 3


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Duplicate JSON field')
        result[key] = value
    return result


def _json(data):
    return json.loads(data.decode('utf-8'), object_pairs_hook=_object,
                      parse_constant=lambda value: (_ for _ in ()).throw(ValueError('Invalid JSON constant')))


def _jpeg_metadata(data):
    """Check markers across all scans, including metadata after an SOS marker."""
    if not data.startswith(b'\xff\xd8'):
        raise ProjectError('invalid', 'Expected a JPEG appearance image')
    position, scanning, jfif = 2, False, False
    while position < len(data):
        if scanning:
            position = data.find(b'\xff', position)
            if position < 0:
                break
        elif data[position] != 255:
            break
        position += 1
        while position < len(data) and data[position] == 255:
            position += 1
        if position >= len(data):
            break
        marker = data[position]
        position += 1
        if scanning and (marker == 0 or 0xd0 <= marker <= 0xd7):
            continue
        scanning = False
        if marker == 0xd9:
            if position == len(data):
                return
            break
        if marker == 0xd8 or position + 2 > len(data):
            break
        length = int.from_bytes(data[position:position + 2], 'big')
        if length < 2 or position + length > len(data):
            break
        payload = data[position + 2:position + length]
        if 0xe0 <= marker <= 0xef or marker == 0xfe:
            if marker != 0xe0 or jfif or len(payload) != 14 or not payload.startswith(b'JFIF\x00'):
                raise ProjectError('invalid', 'Appearance images must contain pixels only')
            jfif = True
        position += length
        scanning = marker == 0xda
    raise ProjectError('invalid', 'Appearance JPEG structure is damaged')


def _png_pixels(data):
    """Allow only static 8-bit RGBA pixels; reject metadata and trailing data."""
    if not data.startswith(b'\x89PNG\r\n\x1a\n'):
        raise ProjectError('invalid', 'Expected a PNG appearance image')
    position, chunks, started = 8, 0, False
    while position + 12 <= len(data):
        size = int.from_bytes(data[position:position + 4], 'big')
        kind = data[position + 4:position + 8]
        end = position + 12 + size
        chunks += 1
        if end > len(data) or chunks > 2048:
            break
        payload = data[position + 8:position + 8 + size]
        if chunks == 1:
            if kind != b'IHDR' or size != 13 or payload[8:] != b'\x08\x06\x00\x00\x00':
                break
        elif kind == b'IDAT':
            started = True
        elif kind == b'IEND' and size == 0 and started and end == len(data):
            return
        else:
            break
        position = end
    raise ProjectError('invalid', 'Appearance PNG must contain normalized pixels only')


def _image(data, identity):
    """Accept stripped JPEG or RGBA PNG bytes without lossy re-encoding."""
    if len(data) > MAX_BYTES:
        raise ProjectError('too_large', 'Appearance image exceeds 8 MiB')
    if sha256(data).hexdigest() != identity:
        raise ProjectError('invalid', 'Appearance image digest does not match')
    png = data.startswith(b'\x89PNG\r\n\x1a\n')
    if png:
        _png_pixels(data)
    else:
        _jpeg_metadata(data)
    try:
        expected = ('PNG', 'RGBA', 'image/png') if png else ('JPEG', 'RGB', 'image/jpeg')
        if validate_upload(data) != expected[2]:
            raise ProjectError('invalid', 'Expected a normalized appearance image')
        with decoder_slot(), Image.open(BytesIO(data)) as image:
            if image.format != expected[0] or image.mode != expected[1] or max(image.size) > 1920:
                raise ProjectError('invalid', 'Expected a normalized appearance image')
            allowed = set() if png else {'jfif', 'jfif_version', 'jfif_unit', 'jfif_density', 'dpi'}
            if (set(image.info) - allowed
                    or image.getexif() or getattr(image, 'n_frames', 1) != 1):
                raise ProjectError('invalid', 'Appearance images must not contain private metadata')
            for marker, payload in getattr(image, 'applist', ()):
                if marker != 'APP0' or len(payload) != 14 or not payload.startswith(b'JFIF\x00'):
                    raise ProjectError('invalid', 'Appearance images must contain pixels only')
            image.load()
        return '.png' if png else '.jpg'
    except ProjectError:
        raise
    except EditError as error:
        raise ProjectError(error.code, str(error)) from error
    except (OSError, ValueError, SyntaxError) as error:
        raise ProjectError('invalid', 'Appearance image cannot be decoded') from error


class AppearanceTransferStore:
    def __init__(self, registry, images):
        self.registry, self.images = registry, images

    def _values(self, value):
        if not isinstance(value, dict) or set(value) != {'template', 'customization'}:
            raise ProjectError('invalid', 'Expected template and customization')
        template = value['template']
        if (not isinstance(template, str) or not re.fullmatch('[a-z][a-z0-9_-]{0,63}', template)
                or template not in self.registry.templates):
            raise ProjectError('invalid', 'The base appearance theme is not installed')
        validate_customization(value['customization'])
        return deepcopy(value)

    def export(self, values):
        values = self._values(values)
        payloads = {}
        for identity in set(values['customization']['images'].values()) - {None}:
            if self.images is None:
                raise ProjectError('unavailable', 'Appearance image storage unavailable')
            try:
                with self.images.path(identity).open('rb') as source:
                    data = source.read(MAX_BYTES + 1)
                suffix = _image(data, identity)
            except (OSError, ValueError) as error:
                raise ProjectError('unavailable', 'Appearance image cannot be exported') from error
            payloads['images/' + identity + suffix] = data
        # Keep older installations able to read presets that need no alpha.
        version = VERSION if any(name.endswith('.png') for name in payloads) else 1
        manifest = {'format': FORMAT, 'version': version, **values}
        encoded = json.dumps(manifest, ensure_ascii=False, sort_keys=True,
                             separators=(',', ':'), allow_nan=False).encode('utf-8')
        with BytesIO() as output:
            with ZipFile(output, 'w', compression=ZIP_STORED) as archive:
                for name, data in [(MANIFEST, encoded), *sorted(payloads.items())]:
                    entry = ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
                    entry.external_attr = (stat.S_IFREG | 0o600) << 16
                    archive.writestr(entry, data)
            return output.getvalue(), values['template'] + '_scriptneko_theme.zip'

    def prepare(self, stream):
        data = stream.read(MAX_ARCHIVE_BYTES + 1)
        if len(data) > MAX_ARCHIVE_BYTES:
            raise ProjectError('too_large', 'Appearance archive exceeds its byte limit')
        try:
            if not data.startswith(b'PK\x03\x04'):
                raise ProjectError('invalid', 'Expected an appearance ZIP archive')
            with ZipFile(BytesIO(data)) as archive:
                entries = archive.infolist()
                if len(entries) > MAX_ENTRIES:
                    raise ProjectError('too_large', 'Appearance archive has too many entries')
                names = [entry.filename for entry in entries]
                if len(names) != len(set(names)) or MANIFEST not in names:
                    raise ProjectError('invalid', 'Duplicate entries or missing appearance manifest')
                for entry in entries:
                    if (entry.filename != MANIFEST and not re.fullmatch(r'images/[0-9a-f]{64}\.(?:jpg|png)', entry.filename)
                            or entry.flag_bits & 1 or entry.is_dir()
                            or entry.compress_type not in (ZIP_STORED, ZIP_DEFLATED)
                            or stat.S_IFMT(entry.external_attr >> 16) not in (0, stat.S_IFREG)):
                        raise ProjectError('invalid', 'Unsupported appearance archive entry')
                    bound = MAX_MANIFEST_BYTES if entry.filename == MANIFEST else MAX_BYTES
                    if entry.file_size > bound:
                        raise ProjectError('too_large', 'Appearance archive entry exceeds its byte limit')
                with archive.open(MANIFEST) as source:
                    manifest_bytes = source.read(MAX_MANIFEST_BYTES + 1)
                if len(manifest_bytes) > MAX_MANIFEST_BYTES:
                    raise ProjectError('too_large', 'Appearance manifest exceeds its byte limit')
                manifest = _json(manifest_bytes)
                if (not isinstance(manifest, dict) or set(manifest) != {'format', 'version', 'template', 'customization'}
                        or manifest['format'] != FORMAT or type(manifest['version']) is not int
                        or manifest['version'] not in (1, VERSION)):
                    raise ProjectError('invalid', 'Unsupported appearance archive manifest')
                values = self._values({key: manifest[key] for key in ('template', 'customization')})
                identities = set(values['customization']['images'].values()) - {None}
                members = {}
                for name in names:
                    if name == MANIFEST:
                        continue
                    identity = name[7:-4]
                    if identity in members or (manifest['version'] == 1 and not name.endswith('.jpg')):
                        raise ProjectError('invalid', 'Unsupported or duplicate appearance image')
                    members[identity] = name
                if set(members) != identities:
                    raise ProjectError('invalid', 'Archive images must exactly match the appearance slots')
                payloads = {}
                for identity in identities:
                    with archive.open(members[identity]) as source:
                        encoded = source.read(MAX_BYTES + 1)
                    if not members[identity].endswith(_image(encoded, identity)):
                        raise ProjectError('invalid', 'Appearance image extension does not match its pixels')
                    payloads[identity] = encoded
                return values, payloads
        except ProjectError:
            raise
        except (BadZipFile, OSError, ValueError, RuntimeError, NotImplementedError, RecursionError) as error:
            raise ProjectError('invalid', 'Appearance archive cannot be decoded') from error

    def publish(self, prepared):
        values, payloads = prepared
        if payloads:
            if self.images is None:
                raise ProjectError('unavailable', 'Appearance image storage unavailable')
            try:
                self.images.publish_validated(payloads)
            except ProjectError:
                raise
            except (OSError, ValueError) as error:
                raise ProjectError('unavailable', 'Appearance images cannot be published') from error
        return {'success': True, 'values': deepcopy(values)}
