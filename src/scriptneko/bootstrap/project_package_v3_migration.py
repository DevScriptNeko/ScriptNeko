"""Explicit offline conversion of non-native project ZIPs, never a runtime reader.

Format 3 did not preserve original native language intent. Its native packages
therefore require a proven native-baseline migration or a new game import.
"""
from hashlib import sha256
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import zipfile

from scriptneko.project_packages import PackageEngine, PackageError, PackageLimits
from scriptneko.project_packages.archive import (file_digest, json_bytes, strict_json, zip_inventory)
from scriptneko.project_packages.zip_index import preflight_zip


def convert(source, destination, *, limits=None):
    limits = limits or PackageLimits()
    source, destination = Path(source).absolute(), Path(destination).absolute()
    if (source == destination or source.is_symlink() or not source.is_file()
            or destination.exists() or destination.is_symlink() or not destination.parent.is_dir()):
        raise PackageError('invalid', 'Choose an existing source ZIP and a new output path')
    for parent in (source.parent, destination.parent):
        if any(p.is_symlink() or p.is_junction() for p in (parent, *parent.parents)):
            raise PackageError('invalid', 'Package conversion paths cannot contain links')
    preflight_zip(source, limits)
    original_digest = file_digest(source)
    engine = PackageEngine(limits=limits)
    with TemporaryDirectory(prefix='.scriptneko-package-v3-', dir=destination.parent) as staging:
        staged = Path(staging) / 'converted.zip'
        with zipfile.ZipFile(source) as archive:
            inventory = zip_inventory(archive, source, limits)
            info = inventory.get('manifest.json')
            if info is None or info.file_size > limits.max_manifest_bytes:
                raise PackageError('invalid', 'Bounded project manifest is required')
            manifest = strict_json(archive.read(info), maximum=limits.max_manifest_bytes)
            if (type(manifest) is not dict or type(manifest.get('version')) is not int
                    or manifest.get('version') != 3):
                raise PackageError('invalid', 'This converter accepts project package format 3 only')
            manifest['version'] = 4
            # Validate the exact current outer structure before copying bytes.
            engine._manifest(manifest, inventory)
            native_path = 'data/native-game-assets.json'
            native_info = inventory.get(native_path)
            if native_info is None or native_info.file_size > 64 * 1024**2:
                raise PackageError('invalid', 'Native baseline declaration is missing or too large')
            if strict_json(archive.read(native_info), maximum=64 * 1024**2) is not None:
                raise PackageError('native_intent_required',
                                   'Native format-3 packages lack original language intent; migrate the source installation or reimport')
            required = sum(item.file_size for item in inventory.values()) + limits.min_free_bytes
            if shutil.disk_usage(destination.parent).free < required:
                raise PackageError('too_large', 'Insufficient conversion disk reserve')
            with zipfile.ZipFile(staged, 'x', compression=zipfile.ZIP_DEFLATED, allowZip64=True) as output:
                output.writestr('manifest.json', json_bytes(manifest, pretty=True))
                for name in sorted(manifest['files']):
                    descriptor = manifest['files'][name]
                    size, digest = 0, sha256()
                    with archive.open(inventory[name]) as incoming, output.open(name, 'w', force_zip64=True) as outgoing:
                        while chunk := incoming.read(1024 * 1024):
                            size += len(chunk)
                            if size > descriptor['size']:
                                raise PackageError('invalid', 'Input member exceeds its declared size')
                            if shutil.disk_usage(destination.parent).free < limits.min_free_bytes + len(chunk):
                                raise PackageError('too_large', 'Conversion would consume the disk reserve')
                            digest.update(chunk)
                            outgoing.write(chunk)
                    if (size, digest.hexdigest()) != (descriptor['size'], descriptor['sha256']):
                        raise PackageError('invalid', 'Input member differs from its immutable evidence')
        verified = engine.preview(staged)
        if file_digest(source) != original_digest:
            raise PackageError('conflict', 'Source ZIP changed during conversion')
        with staged.open('r+b') as stream:
            os.fsync(stream.fileno())
        # An exclusive hard link publishes complete verified bytes atomically;
        # unlike replace it can never overwrite a concurrently created output.
        os.link(staged, destination)
        return {'source_version': 3, 'version': 4, 'source_sha256': original_digest,
                'sha256': verified.digest, 'files': len(verified.files), 'native': False}
