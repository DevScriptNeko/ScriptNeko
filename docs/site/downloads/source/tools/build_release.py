"""Deterministic user package or complete source release; excludes user data.

This is an online bootstrap distribution, not an offline Python bundle.
The archive is reproducible for identical allowlisted bytes, independent of mtimes.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import tomllib
import tempfile
import zipfile

from source_snapshot import ROOT, source_files
from release_materials import verify as verify_materials
from distribution_layout import APPLICATION_MANIFEST, APPLICATION_ROOT, DISTRIBUTION, TEMPLATES, validate_names
from source_archive import ARCHIVE_NAME, create as create_source_archive, require_patcher_projection
from user_distribution import projection, projection_manifest


def build(destination, root=ROOT, *, layout='compact'):
    if layout not in {'compact', 'source'}:
        raise ValueError('Unknown distribution layout')
    destination = Path(destination).absolute()
    if destination.exists():
        raise FileExistsError('Release already exists; choose a new name')
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.scriptneko-release-', dir=destination.parent) as staging:
        archive = Path(staging) / 'release.zip'
        result = _build(archive, root, layout=layout)
        with archive.open('r+b') as stream:
            os.fsync(stream.fileno())
        os.link(archive, destination)
        return result


def _build(destination, root, *, layout='compact'):
    root = Path(root)
    files = source_files(root)
    version = tomllib.loads((root / 'pyproject.toml').read_text(encoding='utf-8'))['project']['version']
    hashes = {path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
              for path in files}
    validate_names(hashes)
    if 'RELEASE.json' in hashes:
        raise ValueError('Source allowlist must not contain a generated release manifest')
    source_delivery = verify_materials(root, hashes)
    if layout == 'compact':
        required = {'LICENSE', 'app.py', 'Start.ps1', 'Start.sh', 'Install.ps1', 'uv.lock',
                    'pyproject.toml', *TEMPLATES.values()}
        if missing := required - hashes.keys():
            raise ValueError('Missing compact distribution source: ' + ', '.join(sorted(missing)))
        selected = projection(root, hashes)
        def read_source(name, maximum):
            with (root / name).open('rb') as stream:
                return stream.read(maximum + 1)
        require_patcher_projection(hashes, selected, read_source)
        with tempfile.TemporaryDirectory(prefix='.scriptneko-source-', dir=Path(destination).parent) as staging:
            capsule = Path(staging) / ARCHIVE_NAME
            delivery = create_source_archive(capsule, root, hashes)
            generated = {ARCHIVE_NAME: capsule.read_bytes(), 'source-manifest.json': projection_manifest(selected)}
            installed = {name: hashes[source] for name, source in selected.items()}
            installed.update({name: hashlib.sha256(raw).hexdigest() for name, raw in generated.items()})
            validate_names(installed)
            manifest = dict(format=2, version=version, distribution=DISTRIBUTION,
                            files=installed, source_delivery=delivery, source_material=source_delivery)
            return _write(destination, root, hashes, selected, generated, manifest, layout=layout)
    manifest = {'format': 1, 'version': version, 'distribution': DISTRIBUTION, 'files': hashes}
    if source_delivery is not None:
        manifest['source_delivery'] = source_delivery
    return _write(destination, root, hashes, {name: name for name in hashes}, {}, manifest, layout=layout)


def _write(destination, root, source_hashes, selected, generated, manifest, *, layout):
    """Publish only bytes checked against the full-source gate or generated here."""
    version = manifest['version']
    hashes = manifest['files']
    inner_raw = json.dumps(manifest, sort_keys=True, indent=2).encode()
    templates = {name: root / source for name, source in TEMPLATES.items()}
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(destination, 'x', compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        def write(name, data):
            entry = zipfile.ZipInfo(name, date_time=(2020, 1, 1, 0, 0, 0))
            entry.create_system = 3
            entry.external_attr = (0o100755 if name.endswith('.sh') else 0o100644) << 16
            entry.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(entry, data, compresslevel=9)
        outer_hashes = {}
        for name, source in sorted(selected.items()):
            data = (root / source).read_bytes()
            if hashlib.sha256(data).hexdigest() != source_hashes[source]:
                raise ValueError(f'Source changed during release packaging: {source}')
            mapped = APPLICATION_ROOT + '/' + name if layout == 'compact' else name
            write(mapped, data)
            outer_hashes[mapped] = hashes[name]
        for name, data in sorted(generated.items()):
            mapped = APPLICATION_ROOT + '/' + name
            write(mapped, data)
            outer_hashes[mapped] = hashes[name]
        if layout == 'compact':
            write(APPLICATION_MANIFEST, inner_raw)
            outer_hashes[APPLICATION_MANIFEST] = hashlib.sha256(inner_raw).hexdigest()
            for name, path in sorted({'LICENSE': root / 'LICENSE', **templates}.items()):
                data = path.read_bytes()
                expected = source_hashes[path.relative_to(root).as_posix()]
                if hashlib.sha256(data).hexdigest() != expected:
                    raise ValueError('Source changed during release packaging: ' + str(path.relative_to(root)))
                write(name, data)
                outer_hashes[name] = expected
            outer = {'format': 3, 'version': version, 'distribution': DISTRIBUTION, 'layout': 'compact',
                     'application_root': APPLICATION_ROOT, 'application_manifest': APPLICATION_MANIFEST,
                     'application_manifest_sha256': outer_hashes[APPLICATION_MANIFEST],
                     'source_delivery': manifest['source_delivery'],
                     'source_material': manifest['source_material'],
                     'files': outer_hashes}
            validate_names([*outer_hashes, 'RELEASE.json'])
            write('RELEASE.json', json.dumps(outer, sort_keys=True, indent=2).encode())
        else:
            write('RELEASE.json', inner_raw)
    return {'version': version, 'files': len(outer_hashes), 'application_files': len(hashes),
            'source_files': len(source_hashes),
            'layout': layout, 'distribution': DISTRIBUTION,
            'sha256': hashlib.sha256(destination.read_bytes()).hexdigest()}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    parser.add_argument('--layout', choices=('compact', 'source'), default='compact',
                        help='Compact user package (default), or flat developer source archive')
    args = parser.parse_args()
    print(json.dumps(build(args.archive, layout=args.layout)))
