"""Integrity checks for the dual-runtime and Windows-only offline distributions.

Hashes detect changed bytes, not publisher identity. No application imports or
runtime installation occur here. SPDX-License-Identifier: GPL-3.0-only
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
import stat
from pathlib import Path
import re
from distribution_layout import safe_name, validate_names
from offline_dependency_review import (REVIEW_PATH, LEGACY_REVIEW_PATH, WINDOWS_REVIEW_PATH,
                                       RC1_REVIEW_PATH, RC1_WINDOWS_REVIEW_PATH, REVIEW_TARGETS,
                                       verify_source as verify_dependency_source,
                                       verify_source_reader, bind_runtime, metadata as review_metadata)
from source_archive import ARCHIVE_NAME, SourceArchive, require_additional_patcher_projections, require_patcher_projection
from user_distribution import projection, projection_manifest

DISTRIBUTION = 'offline-bundled'
WINDOWS_DISTRIBUTION = 'offline-windows'
WINDOWS_TARGET = 'windows-x86_64'
APPLICATION_ROOT = 'system/app'
TARGETS = {'windows-x86_64':'python.exe', 'linux-x86_64':'bin/python3'}
ROOT_FILES = {'ScriptNeko.exe','Start.sh','README.txt','SOURCE.txt','LICENSE','THIRD_PARTY_NOTICES.txt'}
MAX_MANIFEST_BYTES = 32 * 1024 * 1024


def parse(raw):
    if len(raw) > MAX_MANIFEST_BYTES:
        raise ValueError('Offline manifest exceeds its size limit')
    def unique(pairs):
        result = {}
        for key,value in pairs:
            if key in result: raise ValueError('Duplicate offline manifest key')
            result[key] = value
        return result
    value = json.loads(raw, object_pairs_hook=unique)
    if not isinstance(value,dict): raise ValueError('Expected offline manifest object')
    return value


def checked_files(value):
    if not isinstance(value,dict) or not value:
        raise ValueError('Missing offline file inventory')
    validate_names(value)
    if any(not isinstance(digest,str) or not re.fullmatch('[a-f0-9]{64}',digest) for digest in value.values()):
        raise ValueError('Invalid offline checksum')
    return value


def checked_path(root,name):
    path = root.joinpath(*safe_name(name).parts)
    if not path.resolve().is_relative_to(root): raise ValueError('Offline entry escapes package')
    parent=root
    for part in path.relative_to(root).parts:
        parent=parent/part
        if parent.is_symlink() or parent.is_junction(): raise ValueError('Offline package entries must not be links')
    if not path.is_file(): raise ValueError('Missing offline entry: '+name)
    return path


def file_hash(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def inventory_hashes(paths, *, parallel=False):
    """Keep the original order while overlapping Windows file-open latency."""
    if not parallel or len(paths) < 128:
        return {name: file_hash(path) for name, path in paths.items()}
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=4) as pool:
        digests = pool.map(file_hash, paths.values(), buffersize=8)
        return dict(zip(paths, digests, strict=True))



def manifest_paths(root, names):
    """Check each directory once instead of resolving every ancestor per file.

    Names are portable relative paths. An lstat of each parent and file rejects
    symlinks/junctions/reparse points without following them. The package is
    read-only during acceptance; hashes still detect concurrent content changes.
    """
    parents=set()
    for name in names:
        parts=safe_name(name).parts
        parents.update('/'.join(parts[:i]) for i in range(1,len(parts)))
    def checked(path, directory):
        data=os.stat(path,follow_symlinks=False)
        if stat.S_ISLNK(data.st_mode) or getattr(data,'st_file_attributes',0)&getattr(stat,'FILE_ATTRIBUTE_REPARSE_POINT',0x400):
            raise ValueError('Offline package entries must not be links')
        if not (stat.S_ISDIR(data.st_mode) if directory else stat.S_ISREG(data.st_mode)):
            raise ValueError('Unexpected offline entry type')
        return path
    for name in sorted(parents,key=lambda value:(value.count('/'),value)):
        checked(root.joinpath(*name.split('/')),True)
    return {name:checked(root.joinpath(*name.split('/')),False)for name in names}


def combined_review_path(files, *, windows_only=False):
    # Use the newest record in this snapshot. Only pre-RC1 dual-runtime
    # packages can use the historical, less strict package comparison.
    paths = ((WINDOWS_REVIEW_PATH, RC1_WINDOWS_REVIEW_PATH) if windows_only
             else (REVIEW_PATH, RC1_REVIEW_PATH, LEGACY_REVIEW_PATH))
    return next((path for path in paths if path in files), paths[0])


def archived_source(paths, inner, outer, installed):
    """Bind the exact installed projection to its complete preferred source."""
    if (type(inner.get('format')) is not int or inner.get('format') != 2
            or 'source_material' not in inner or 'source_material' not in outer
            or inner.get('source_delivery') != outer.get('source_delivery')
            or inner.get('source_material') != outer.get('source_material')):
        raise ValueError('Source archive and application metadata disagree')
    name = APPLICATION_ROOT + '/' + ARCHIVE_NAME
    if name not in paths:
        raise ValueError('Missing installed source archive')
    with SourceArchive(paths[name], inner['source_delivery']) as archive:
        selected = projection(None, archive.files)
        companion = require_patcher_projection(archive.files,selected,archive.read)
        if companion != (inner['source_material'] or {}).get('stock_copy_patcher'):
            raise ValueError('Optional Distant installer source material differs from the archived source')
        optional = require_additional_patcher_projections(archive.files, selected, archive.read)
        if any(value != (inner['source_material'] or {}).get(key) for key, value in optional.items()):
            raise ValueError('Optional installer source material differs from the archived source')
        expected = {name: archive.files[original] for name, original in selected.items()}
        raw = projection_manifest([*selected, 'source-manifest.json', ARCHIVE_NAME])
        expected.update({ARCHIVE_NAME: installed.get(ARCHIVE_NAME),
                         'source-manifest.json': hashlib.sha256(raw).hexdigest()})
        if installed != expected:
            raise ValueError('Installed projection differs from its archived source')
        path = paths[APPLICATION_ROOT + '/source-manifest.json']
        if path.stat().st_size != len(raw) or path.read_bytes() != raw:
            raise ValueError('Installed source manifest differs from the exact projection')
        path = combined_review_path(archive.files, windows_only=outer['distribution'] == WINDOWS_DISTRIBUTION)
        review = verify_source_reader(archive.files, archive.read, archive.digest, review_path=path)
        return dict(archive.files), review


def verify(root, *, pristine=False):
    root=Path(root).resolve();raw=checked_path(root,'RELEASE.json').read_bytes();outer=parse(raw)
    windows_only=outer.get('distribution')==WINDOWS_DISTRIBUTION
    distribution=WINDOWS_DISTRIBUTION if windows_only else DISTRIBUTION
    targets={WINDOWS_TARGET:TARGETS[WINDOWS_TARGET]} if windows_only else TARGETS
    roots=ROOT_FILES-{'Start.sh'} if windows_only else ROOT_FILES
    if (type(outer.get('format')) is not int or outer.get('format') not in ((4,) if windows_only else (3,4))
            or outer.get('distribution')!=distribution
            or outer.get('application_root')!=APPLICATION_ROOT
            or outer.get('targets')!=list(targets)):
        raise ValueError('Invalid offline distribution format or targets')
    files=checked_files(outer.get('files'))
    if not roots.issubset(files): raise ValueError('Missing offline launcher or notice material')
    allowed_root=roots|({'Start.ps1'} if 'release_review' not in outer else set())
    if any(name not in allowed_root and not name.startswith(('system/app/','system/runtime/','system/launcher/')) for name in files):
        raise ValueError('Unexpected offline distribution entry')
    paths=manifest_paths(root,files)
    if windows_only:
        actual_hashes=inventory_hashes(paths,parallel=True)
    for name,digest in files.items():
        actual=actual_hashes[name] if windows_only else file_hash(paths[name])
        if actual!=digest:raise ValueError('Offline file changed: '+name)
    inner=parse(paths[APPLICATION_ROOT+'/RELEASE.json'].read_bytes())
    installed=checked_files(inner.get('files'))
    mapped={APPLICATION_ROOT+'/'+name:digest for name,digest in installed.items()}
    expected={name:digest for name,digest in files.items() if name.startswith(APPLICATION_ROOT+'/') and name!=APPLICATION_ROOT+'/RELEASE.json'}
    if mapped!=expected or inner.get('distribution')!=distribution or inner.get('version')!=outer.get('version'):
        raise ValueError('Shared source and outer manifests disagree')
    dependency_review=None
    source=installed
    if outer['format']==4:
        if 'release_review' not in outer or 'release_review' not in inner:
            raise ValueError('Missing scoped release review metadata')
        source,dependency_review=archived_source(paths,inner,outer,installed)
    elif (any(name.casefold()==ARCHIVE_NAME.casefold() for name in installed)
            or any(isinstance(value,dict) and value.get('delivery')=='same-package-source-archive'
                   for value in (outer.get('source_delivery'),inner.get('source_delivery')))):
        raise ValueError('Source archive metadata requires offline format4')
    if 'release_review' in outer or 'release_review' in inner:
        if 'public_redistribution_clearance' in outer or 'public_redistribution_clearance' in inner:
            raise ValueError('Reviewed release cannot carry a legacy clearance flag')
        if outer.get('legal_guarantee') is not False or inner.get('legal_guarantee') is not False:
            raise ValueError('Scoped dependency review must not claim a legal guarantee')
        if dependency_review is None:
            dependency_review=verify_dependency_source(root/APPLICATION_ROOT,source,review_path=combined_review_path(source))
        release_review=review_metadata(dependency_review)
        if (outer.get('release_review')!=release_review or inner.get('release_review')!=release_review
                or outer['release_review'].get('legal_guarantee') is not False
                or inner['release_review'].get('legal_guarantee') is not False):
            raise ValueError('Release review metadata and source record disagree')
    else:
        # Original format3 packages are readable as unreviewed checkpoints. A
        # review-bearing source or new metadata cannot silently downgrade to it.
        if (any(path in source for path in REVIEW_TARGETS) or 'legal_guarantee' in outer or 'legal_guarantee' in inner
                or type(outer.get('public_redistribution_clearance')) is not bool
                or 'Start.ps1' not in files):
            raise ValueError('Missing scoped release review metadata')
        release_review=dict(status='unreviewed-legacy',legal_guarantee=False)
    summaries=[]
    if windows_only:
        from windows_local import verify_layout
        verify_layout(outer, paths, source)
    for target,python in targets.items():
        prefix='system/runtime/'+target+'/'
        runtime_raw=paths[prefix+'RUNTIME.json'].read_bytes();runtime=parse(runtime_raw)
        selected=checked_files(runtime.get('files'))
        if runtime.get('target')!=target or runtime.get('python')!=python or runtime.get('lock_sha256')!=source.get('uv.lock'):
            raise ValueError('Bundled runtime does not match the source lock')
        if {prefix+name:digest for name,digest in selected.items()}!={name:digest for name,digest in files.items() if name.startswith(prefix) and name!=prefix+'RUNTIME.json'}:
            raise ValueError('Runtime and outer manifests disagree')
        if dependency_review is not None:
            bind_runtime(target,runtime,runtime_raw,dependency_review)
        packages=runtime.get('packages')
        if type(packages) is not list or not packages:
            raise ValueError('Runtime package inventory missing')
        summaries.append(dict(target=target,packages=len(packages),files=len(selected),
                              runtime_manifest_sha256=hashlib.sha256(runtime_raw).hexdigest()))
    if (outer.get('runtimes')!=summaries
            or any(type(row.get('files')) is not int or type(row.get('packages')) is not int
                   for row in outer.get('runtimes',[]))):
        raise ValueError('Runtime summaries and verified manifests disagree')
    if pristine:
        actual=set()
        for path in root.rglob('*'):
            if path.is_symlink() or path.is_junction():raise ValueError('Offline package contains a link')
            if path.is_file():actual.add(path.relative_to(root).as_posix())
        if actual!=set(files)|{'RELEASE.json'}:raise ValueError('Unlisted file in pristine offline package')
    return dict(distribution=distribution,version=outer['version'],files=len(files),source_files=len(source),installed_files=len(installed),
                targets=list(targets),pristine=pristine,manifest_sha256=hashlib.sha256(raw).hexdigest(),
                legal_guarantee=False,release_review=release_review)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('root',type=Path);parser.add_argument('--pristine',action='store_true');args=parser.parse_args()
    print(json.dumps(verify(args.root,pristine=args.pristine),indent=2))
