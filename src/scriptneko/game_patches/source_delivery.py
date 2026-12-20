"""Explicit, bounded source delivery for each frozen GPL patcher build.

No runtime discovery of project files is allowed here. The builder copies only
SOURCE_FILES; the player saves the already embedded ZIP without unpacking paths.
"""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys
from zipfile import BadZipFile, ZipFile

from . import RUNTIME_VERSION
from .errors import PatchError


SOURCE_NAME = 'ScriptNekoPatcher-source.zip'
RESOURCE_DIRECTORY = 'scriptneko-source'
BRAND_RESOURCE_DIRECTORY = 'scriptneko-brand'
BRAND_FILES = ('tools/launcher_assets/scriptneko.ico',
               'tools/launcher_assets/scriptneko-icon.png')
MAX_SOURCE_BYTES = 8 * 1024**2
MAX_UNPACKED_BYTES = 16 * 1024**2
SOURCE_FILES = (
    'LICENSE', 'LICENSING.md',
    'src/scriptneko/__init__.py',
    'src/scriptneko/game_patches/__init__.py',
    'src/scriptneko/game_patches/delta.py',
    'src/scriptneko/game_patches/short_stock_delta.py',
    'src/scriptneko/game_patches/errors.py',
    'src/scriptneko/game_patches/embedded.py',
    'src/scriptneko/game_patches/pe_icon.py',
    'src/scriptneko/game_patches/install.py',
    'src/scriptneko/game_patches/reader.py',
    'src/scriptneko/game_patches/runtime_gui.py',
    'src/scriptneko/game_patches/localization.py',
    'src/scriptneko/game_patches/runtime_strings.py',
    'src/scriptneko/game_patches/source_delivery.py',
    'src/scriptneko/game_application/__init__.py',
    'src/scriptneko/game_application/native.py',
    'src/scriptneko/game_library/__init__.py',
    'src/scriptneko/game_library/covers.py',
    'src/scriptneko/game_library/epic.py',
    'src/scriptneko/game_library/gog.py',
    'src/scriptneko/game_library/metadata.py',
    'src/scriptneko/game_library/models.py',
    'src/scriptneko/game_library/paths.py',
    'src/scriptneko/game_library/registry.py',
    'src/scriptneko/game_library/steam.py',
    'tools/game_patcher_entry.py', 'tools/build_game_patcher.py',
    'tools/game-patcher/README.md', 'tools/game-patcher/requirements.txt',
    'tools/vendor/game-patcher-licenses/manifest.json',
    'tools/vendor/game-patcher-licenses/OpenSSL-LICENSE.txt',
    'tools/vendor/game-patcher-licenses/OpenSSL-AUTHORS.txt',
    'tools/vendor/game-patcher-licenses/libffi-LICENSE.txt',
    'tools/vendor/game-patcher-licenses/zlib-ng-LICENSE.txt',
    # The shared renderer also checks its mascot output. Keep its exact inputs
    # and locked build tools so extracted preferred source can recreate every
    # branded file without reaching back into an application checkout.
    'appearance/neko/logo.svg',
    'appearance/neko/logo-transparent.svg',
    'appearance/neko/logo-mascot.svg',
    *BRAND_FILES,
    'tools/launcher_assets/scriptneko-mascot.png',
    'tools/launcher_assets/PROVENANCE.json',
    'tools/derive_brand_logo.py',
    'tools/build_launcher_assets.cjs',
    'package.json', 'pnpm-lock.yaml',
    'docs/licenses/ASSETS.md', 'docs/licenses/assets.json',
)
GENERATED_SOURCE_FILES = {'SOURCE_MANIFEST.json', 'THIRD_PARTY_LICENSES.txt'}


def source_fingerprint(root):
    digest = sha256()
    for name in sorted(SOURCE_FILES):
        digest.update(name.encode('utf-8') + b'\0' + sha256((Path(root) / name).read_bytes()).digest() + b'\n')
    return digest.hexdigest()


def evidence(raw):
    return {'size': len(raw), 'sha256': sha256(raw).hexdigest()}


def validate_source_bundle(raw, expected):
    """Verify the outer checksum and every explicit member before any output."""
    try:
        if (type(raw) is not bytes or not 0 < len(raw) <= MAX_SOURCE_BYTES
                or type(expected) is not dict or set(expected) != {'size', 'sha256'}
                or type(expected['size']) is not int or type(expected['sha256']) is not str
                or not re.fullmatch('[a-f0-9]{64}', expected['sha256'])
                or evidence(raw) != expected):
            raise ValueError('source checksum')
        with ZipFile(BytesIO(raw)) as archive:
            names = archive.namelist()
            if (len(names) != len(set(names)) or set(names) != set(SOURCE_FILES) | GENERATED_SOURCE_FILES
                    or sum(item.file_size for item in archive.infolist()) > MAX_UNPACKED_BYTES
                    or any(item.flag_bits & 1 or item.is_dir() or item.file_size > MAX_SOURCE_BYTES
                           for item in archive.infolist())):
                raise ValueError('source entries')
            manifest = json.loads(archive.read('SOURCE_MANIFEST.json'))
            if (type(manifest) is not dict or manifest.get('format') != 1
                    or manifest.get('runtime_version') != RUNTIME_VERSION
                    or type(manifest.get('files')) is not dict
                    or set(manifest['files']) != set(SOURCE_FILES) | {'THIRD_PARTY_LICENSES.txt'}):
                raise ValueError('source manifest')
            digest = sha256()
            for name in sorted(manifest['files']):
                data = archive.read(name)
                if evidence(data) != manifest['files'][name]:
                    raise ValueError('source member checksum')
                if name in SOURCE_FILES:
                    digest.update(name.encode('utf-8') + b'\0' + sha256(data).digest() + b'\n')
            if digest.hexdigest() != manifest.get('source_fingerprint'):
                raise ValueError('source fingerprint')
            return manifest
    except (BadZipFile, KeyError, OSError, TypeError, ValueError, RuntimeError) as error:
        raise PatchError('source_unavailable') from error


def embedded_source():
    """Return only frozen build resources; never scan the user's filesystem."""
    try:
        if not getattr(sys, 'frozen', False) or not hasattr(sys, '_MEIPASS'):
            raise ValueError('not frozen')
        directory = Path(sys._MEIPASS) / RESOURCE_DIRECTORY
        with (directory / 'source.json').open('rb') as stream:
            metadata_raw = stream.read(4097)
        if len(metadata_raw) > 4096:
            raise ValueError('source metadata')
        metadata = json.loads(metadata_raw)
        if (type(metadata) is not dict or set(metadata) != {'format', 'runtime_version', 'size', 'sha256'}
                or metadata['format'] != 1 or metadata['runtime_version'] != RUNTIME_VERSION):
            raise ValueError('source metadata')
        with (directory / SOURCE_NAME).open('rb') as stream:
            raw = stream.read(MAX_SOURCE_BYTES + 1)
        expected = {key: metadata[key] for key in ('size', 'sha256')}
        validate_source_bundle(raw, expected)
        return raw
    except (OSError, TypeError, ValueError, KeyError) as error:
        if isinstance(error, PatchError):
            raise
        raise PatchError('source_unavailable') from error


def save_source(destination):
    """Explicit save only: no overwrite, no game access, no network request."""
    raw = embedded_source()
    created = False
    try:
        with Path(destination).open('xb') as stream:
            created = True
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
    except OSError as error:
        if created:
            Path(destination).unlink(missing_ok=True)
        raise PatchError('source_save_failed') from error
    return evidence(raw)
