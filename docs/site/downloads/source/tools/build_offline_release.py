"""Build one offline ZIP with a runnable projection and complete source capsule.

All dependencies must already exist in reviewed exported runtime archives.
This builder never installs packages, downloads material or includes user data.
SPDX-License-Identifier: GPL-3.0-only
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import struct
import tempfile
import tomllib
import zipfile

from source_snapshot import ROOT, source_files
from release_materials import verify as verify_materials
from distribution_layout import validate_names
from offline_distribution import (DISTRIBUTION, WINDOWS_DISTRIBUTION, WINDOWS_TARGET,
                                  APPLICATION_ROOT, ROOT_FILES, TARGETS, checked_files, parse, file_hash, inventory_hashes)
from offline_dependency_review import (REVIEW_PATH, WINDOWS_REVIEW_PATH,
                                       verify_source as verify_dependency_source, bind_runtime, metadata as review_metadata)
from source_archive import (ARCHIVE_NAME, create as create_source_archive, require_additional_patcher_projections,
                            require_patcher_projection)
from user_distribution import projection, projection_manifest

START_SH = '''#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-only
set -eu
release_root=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd -P)
case "$(uname -sm)" in 'Linux x86_64') ;; *) printf '%s\\n' 'This package supports Linux x64; use ScriptNeko.exe on Windows.' >&2; exit 1 ;; esac
python="$release_root/system/runtime/linux-x86_64/bin/python3"
entry="$release_root/system/app/tools/offline_boot.py"
if [ ! -f "$python" ] || [ ! -f "$entry" ]; then
    printf '%s\\n' 'Bundled files are missing. Extract the entire ScriptNeko ZIP.' >&2
    exit 1
fi
if [ ! -x "$python" ]; then chmod u+x -- "$python"; fi
exec "$python" -I -B "$entry" "$@"
'''
START_PS1 = '''# SPDX-License-Identifier: GPL-3.0-only
param([string]$DataDir,[ValidateSet('local','team')][string]$Profile='local',[string]$BindHost,[ValidateRange(1,65535)][int]$Port,[switch]$NoBrowser,[Parameter(ValueFromRemainingArguments=$true)][string[]]$AppArgs)
$ErrorActionPreference='Stop'
$releaseRoot=[System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot '../..'))
$launcher=Join-Path $releaseRoot 'ScriptNeko.exe'
if(-not (Test-Path -LiteralPath $launcher -PathType Leaf)){throw 'Extract the entire ScriptNeko ZIP before starting.'}
$arguments=@('--profile',$Profile)
if($PSBoundParameters.ContainsKey('Port')){$arguments+=@('--port',([string]$Port))}
if($DataDir){$arguments+=@('--data-dir',$DataDir)}
if($BindHost){$arguments+=@('--host',$BindHost)}
if($NoBrowser){$arguments+='--no-browser'}
& $launcher @arguments @AppArgs
exit $LASTEXITCODE
'''
README = '''ScriptNeko — one offline package for Windows and Linux x64

Extract the entire ZIP before starting. Keep the system folder beside the launcher.
On Windows use Extract All and choose a short local path such as C:\\ScriptNeko.
Both platforms use the same application. Choose the instructions for your OS.
Windows 10/11 x64: double-click ScriptNeko.exe. A splash appears during startup.
Before using the Windows components, read and agree to the Microsoft
Distributable Code terms in THIRD_PARTY_NOTICES.txt. These conditions apply
only to Microsoft code. ScriptNeko's original code remains GPL-3.0-only.
Linux: run sh Start.sh. Requires x86-64 Linux with glibc 2.34 or newer.
Musl-based systems and ARM are not this Linux target. The same application
source serves both systems. The bundled cryptography extension sets this glibc
minimum; Linux distributions and optional desktop features still need their
normal operating-system facilities.

No Python, uv, pip or library download occurs on first launch. The default
system browser opens after the local server becomes ready. Its first-run wizard
lets you choose the interface language and create an administrator account.
Local editing works without internet. Online translation providers, VNDB,
Cloudflare and repository downloads require a connection when used.
Separately installed tools, games and AI models are not part of this ZIP.

Server: sh Start.sh --profile team --host 127.0.0.1 --no-browser
Setup on a headless machine: use a loopback SSH tunnel or the documented local
bootstrap command. Never expose an unclaimed setup token to other users.

Forgot administrator password: stop the application, then run
  ScriptNeko.exe --reset-admin-password --admin-username admin
or on Linux
  sh Start.sh --reset-admin-password --admin-username admin
The console securely prompts for the new password; there is no default password
or unauthenticated remote reset. Use your actual administrator account name.

Integrity check: ScriptNeko.exe --verify-package, or sh Start.sh --verify-package
Runtime check: ScriptNeko.exe --runtime-info, or sh Start.sh --runtime-info
This build is unsigned. Hashes detect changed files but do not identify the publisher.

Data remains outside the package in your selected data directory. Back it up;
upgrading/re-extracting application files does not replace the selected database.
Manual: system/app/docs/site/index.html
Recovery: system/app/docs/site/administration/users-and-sharing.html
Server: system/app/docs/site/operations/server.html
License and exact editable source: SOURCE.txt, LICENSE and system/app/ScriptNeko-source.zip
Native/dependency notices: THIRD_PARTY_NOTICES.txt and each runtime's metadata.
The exact dependency review, source and runtime bindings are recorded in RELEASE.json.
This scoped technical review is not a legal or ownership guarantee, or permission
to redistribute game assets. Dependencies retain their individual terms.
'''
SOURCE = '''ScriptNeko original code: GPL-3.0-only.

The exact editable shared application, tests, documentation and launcher/build
sources accompanying this binary package are in system/app/ScriptNeko-source.zip.
Extract that archive into a new directory. Its SNAPSHOT_HASHES.json records every
original source file. Start with LICENSING.md, docs/THIRD_PARTY.md, pyproject.toml,
uv.lock and tools/build_offline_release.py in the extracted source. See
docs/licenses/OFFLINE_REVIEW_1.0.0rc1.md for platform-specific inputs.
No signing key is included. Third-party packages and
runtimes retain their original terms, metadata and notices.

Build inputs are exported using tools/offline_runtime.py from clean locked
production environments on Windows (--windows-portable) and Linux. Build the Windows launcher
with tools/build_offline_launcher.py and the pinned requirements documented in
tools/game-patcher/requirements.txt. Supply both runtime ZIPs and the launcher
directory to tools/build_offline_release.py. No network or package installer is
called by the release builder or ordinary bundled application launch.

Runtime fingerprints and complete file inventories are in system/runtime/*/RUNTIME.json.
Frozen launcher source/build hashes and its exact notice are under system/launcher/.
Scoped dependency review and exact material/runtime bindings:
  docs/licenses/OFFLINE_DEPENDENCY_REVIEW_1.0.0rc1.json inside ScriptNeko-source.zip
GNU native-library source, notices and platform-specific build evidence:
  tools/vendor/numpy-gnu-runtime/README.md inside ScriptNeko-source.zip
  tools/vendor/numpy-gnu-runtime/ inside ScriptNeko-source.zip

Interpreter build/native-library obligations apply to the exact runtime closure.
The scoped technical review is not a legal/ownership guarantee or authorization
to redistribute game assets.
'''


LAUNCHER_SOURCES = {'tools/offline_launcher.py','tools/offline_splash.py','tools/build_offline_launcher.py',
                    'tools/game-patcher/requirements.txt','tools/launcher_assets/scriptneko.ico',
                    'tools/launcher_assets/PROVENANCE.json',
                    'appearance/neko/logo.svg','tools/build_launcher_assets.cjs','tools/launcher_assets/scriptneko-icon.png',
                    'appearance/neko/logo-transparent.svg','tools/derive_brand_logo.py',
                    'appearance/neko/logo-mascot.svg','tools/launcher_assets/scriptneko-mascot.png','pyproject.toml'}


def gui_launcher(raw):
    try:
        if not raw.startswith(b'MZ'):raise ValueError('Launcher is not a Windows executable')
        pe=struct.unpack_from('<I',raw,0x3c)[0]
        if raw[pe:pe+4]!=b'PE\x00\x00' or struct.unpack_from('<H',raw,pe+4)[0]!=0x8664:
            raise ValueError('Launcher is not a Windows x64 executable')
        optional=pe+24
        if struct.unpack_from('<H',raw,pe+20)[0]<70 or struct.unpack_from('<H',raw,optional)[0]!=0x20b:
            raise ValueError('Invalid Windows launcher optional header')
        if struct.unpack_from('<H',raw,optional+68)[0]!=2:
            raise ValueError('Launcher must use the graphical Windows subsystem')
    except struct.error as error:
        raise ValueError('Truncated Windows launcher header') from error


def runtime_manifest(archive, target, lock_hash):
    members=archive.infolist();names=[row.filename for row in members]
    if len(names)!=len(set(names)) or len(names)>100000:
        raise ValueError('Duplicate or excessive runtime archive members')
    validate_names(names)
    if 'RUNTIME.json' not in names: raise ValueError('Missing runtime manifest')
    raw=archive.read('RUNTIME.json');manifest=parse(raw);files=checked_files(manifest.get('files'))
    if (manifest.get('format')!=1 or manifest.get('target')!=target
            or manifest.get('python')!=TARGETS[target] or manifest.get('python_version')!='3.14.8'
            or manifest.get('lock_sha256')!=lock_hash or set(names)!=set(files)|{'RUNTIME.json'}):
        raise ValueError('Runtime target, Python, lock or member inventory mismatch')
    modes=manifest.get('modes')
    if not isinstance(modes,dict) or set(modes)!=set(files) or any(mode not in {0o644,0o755}for mode in modes.values()):
        raise ValueError('Invalid portable runtime modes')
    for info in members:
        if info.is_dir() or info.file_size>2*1024**3 or (info.external_attr>>16)&0o170000 not in {0,0o100000}:
            raise ValueError('Unsafe runtime member type or size')
    if sum(row.file_size for row in members)>8*1024**3:raise ValueError('Runtime exceeds supported size')
    if not manifest.get('notices') or not manifest.get('packages'):raise ValueError('Runtime notice/dependency inventory missing')
    return manifest,raw


def application_inventory(root, *, include_distant_patcher=False, parallel=False):
    files = source_files(root, include_distant_patcher=include_distant_patcher)
    paths = {path.relative_to(root).as_posix(): path for path in files}
    hashes = inventory_hashes(paths, parallel=parallel)
    return hashes, verify_materials(root, hashes)


def build(destination, windows_runtime, linux_runtime, launcher, *, root=ROOT, include_distant_patcher=False,
          windows_only=False):
    root=Path(root).resolve();destination=Path(destination).resolve();launcher=Path(launcher).resolve()
    if destination.exists():raise FileExistsError('Choose a new offline ZIP destination')
    if windows_only != (linux_runtime is None):
        raise ValueError('Choose the exact offline runtime targets explicitly')
    distribution=WINDOWS_DISTRIBUTION if windows_only else DISTRIBUTION
    runtimes={WINDOWS_TARGET:windows_runtime}
    if not windows_only:
        runtimes['linux-x86_64']=linux_runtime
    hashes, source_material = application_inventory(root, include_distant_patcher=include_distant_patcher,
                                                     parallel=windows_only)
    review_path=WINDOWS_REVIEW_PATH if windows_only else REVIEW_PATH
    dependency_review=verify_dependency_source(root,hashes,review_path=review_path)
    release_review=review_metadata(dependency_review)
    if source_material:
        source_material = dict(source_material, offline_application_runtime='bundled-locked-production')
        if isinstance(source_material.get('application'), dict):
            source_material['application'] = dict(source_material['application'],
                                                  delivery='same-package-source-archive')
    version=tomllib.loads((root/'pyproject.toml').read_text('utf8'))['project']['version']
    for required in ('tools/offline_boot.py','tools/offline_launcher.py','tools/build_offline_launcher.py','tools/offline_runtime.py','tools/build_offline_release.py','tools/offline_distribution.py','tools/offline_dependency_review.py','tools/source_archive.py','tools/user_distribution.py'):
        if required not in hashes:raise ValueError('Missing offline source: '+required)
    launcher_raw=(launcher/'launcher.json').read_bytes();launcher_info=parse(launcher_raw)
    if windows_only:
        from windows_local import check_launcher, package_text
        check_launcher(launcher_info, version, hashes)
    if (type(launcher_info.get('format')) is not int or launcher_info.get('format')!=2 or launcher_info.get('platform')!='windows-x86_64'
            or launcher_info.get('console') is not False
            or type(launcher_info.get('windows_subsystem')) is not int or launcher_info.get('windows_subsystem')!=2
            or launcher_info.get('normal_child_console') is not False
            or launcher_info.get('splash_backend')!='win32-gdi'
            or launcher_info.get('readiness')!='owned-child-cli-milestone-and-healthz'):
        raise ValueError('Invalid graphical launcher build manifest')
    if file_hash(launcher/'ScriptNeko.exe')!=launcher_info.get('executable_sha256') or file_hash(launcher/'THIRD_PARTY_NOTICES.txt')!=launcher_info.get('notices_sha256'):
        raise ValueError('Launcher or its notices changed')
    if (type(launcher_info.get('source_files')) is not dict
            or set(launcher_info['source_files'])!=LAUNCHER_SOURCES
            or not LAUNCHER_SOURCES.issubset(hashes)):
        raise ValueError('Launcher must name its exact editable source/build requirements')
    gui_launcher((launcher/'ScriptNeko.exe').read_bytes())
    if launcher_info.get('icon_sha256')!=hashes.get('tools/launcher_assets/scriptneko.ico'):
        raise ValueError('Launcher icon differs from its exact source asset')
    for name,expected in launcher_info.get('source_files',{}).items():
        if name not in hashes or hashes[name]!=expected:raise ValueError('Launcher source differs from the actual binary build')
    selected = projection(root, hashes)
    require_patcher_projection(hashes,selected,lambda name,maximum:(root/name).read_bytes())
    require_additional_patcher_projections(hashes,selected,lambda name,maximum:(root/name).read_bytes())
    outer_hashes={};destination.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.scriptneko-offline-',dir=destination.parent)as temporary:
        pending=Path(temporary)/'release.zip'
        source_path=Path(temporary)/ARCHIVE_NAME
        source_delivery=create_source_archive(source_path,root,hashes)
        projected_manifest=projection_manifest([*selected,'source-manifest.json',ARCHIVE_NAME])
        installed_hashes={name:hashes[original] for name,original in selected.items()}
        installed_hashes.update({ARCHIVE_NAME:file_hash(source_path),
            'source-manifest.json':hashlib.sha256(projected_manifest).hexdigest()})
        source=dict(format=2,version=version,distribution=distribution,files=installed_hashes,
                    source_delivery=source_delivery,source_material=source_material,
                    legal_guarantee=False,release_review=release_review)
        with zipfile.ZipFile(pending,'x',zipfile.ZIP_DEFLATED,compresslevel=6)as output:
            def write(name,data,mode=0o644):
                if name in outer_hashes:raise ValueError('Offline entry collision')
                info=zipfile.ZipInfo(name,(2020,1,1,0,0,0));info.create_system=3;info.external_attr=(0o100000|mode)<<16;info.compress_type=zipfile.ZIP_DEFLATED
                output.writestr(info,data,compresslevel=6);outer_hashes[name]=hashlib.sha256(data).hexdigest()
            def write_file(name,path,expected):
                if name in outer_hashes:raise ValueError('Offline entry collision')
                info=zipfile.ZipInfo(name,(2020,1,1,0,0,0));info.create_system=3
                info.external_attr=0o100644<<16;info.compress_type=zipfile.ZIP_DEFLATED
                info.file_size=path.stat().st_size
                digest=hashlib.sha256()
                with path.open('rb')as source,output.open(info,'w')as member:
                    while chunk:=source.read(1024*1024):
                        digest.update(chunk);member.write(chunk)
                if digest.hexdigest()!=expected:raise ValueError('Source archive changed while packaging')
                outer_hashes[name]=expected
            for name,original in sorted(selected.items()):
                data=(root/original).read_bytes()
                if hashlib.sha256(data).hexdigest()!=hashes[original]:raise ValueError('Source changed while packaging: '+original)
                write(APPLICATION_ROOT+'/'+name,data,0o755 if name.endswith('.sh')else 0o644)
            write(APPLICATION_ROOT+'/source-manifest.json',projected_manifest)
            write_file(APPLICATION_ROOT+'/'+ARCHIVE_NAME,source_path,installed_hashes[ARCHIVE_NAME])
            write(APPLICATION_ROOT+'/RELEASE.json',json.dumps(source,sort_keys=True,indent=2).encode())
            runtime_summaries=[]
            for target,path in runtimes.items():
                with zipfile.ZipFile(path)as runtime:
                    manifest,raw=runtime_manifest(runtime,target,hashes['uv.lock'])
                    bind_runtime(target,manifest,raw,dependency_review)
                    vendor_name='tools/vendor/python-runtime/'+target+'/manifest.json'
                    if vendor_name not in hashes or manifest.get('native_build_source')!=json.loads((root/vendor_name).read_bytes()):
                        raise ValueError('Runtime lacks the matching reviewed interpreter/native notice evidence')
                    if manifest['files'].get('build-notices/manifest.json')!=hashes[vendor_name]:
                        raise ValueError('Runtime native provenance manifest differs from corresponding source')
                    for name,expected in manifest['native_build_source']['files'].items():
                        if manifest['files'].get('build-notices/'+name)!=expected or hashes.get('tools/vendor/python-runtime/'+target+'/'+name)!=expected:
                            raise ValueError('Runtime notice differs from the delivered source evidence')
                    for name,expected in manifest['native_build_source']['base_files'].items():
                        if target=='linux-x86_64' and Path(name).name.startswith('_dbm.'):
                            if name in manifest['files']:raise ValueError('Unneeded Sleepycat backend must not be bundled')
                            continue
                        if manifest['files'].get(name)!=expected:raise ValueError('Interpreter differs from reviewed source build: '+name)
                    for name,expected in manifest['files'].items():
                        data=runtime.read(name)
                        if hashlib.sha256(data).hexdigest()!=expected:raise ValueError('Runtime member changed: '+name)
                        write('system/runtime/'+target+'/'+name,data,manifest['modes'][name])
                    write('system/runtime/'+target+'/RUNTIME.json',raw)
                    runtime_summaries.append(dict(target=target,packages=len(manifest['packages']),files=len(manifest['files']),runtime_manifest_sha256=hashlib.sha256(raw).hexdigest()))
            for name in ('launcher.json','THIRD_PARTY_NOTICES.txt'):
                write('system/launcher/'+name,(launcher/name).read_bytes())
            write('ScriptNeko.exe',(launcher/'ScriptNeko.exe').read_bytes(),0o755)
            texts=package_text(version) if windows_only else {'Start.sh':START_SH,'README.txt':README,'SOURCE.txt':SOURCE}
            write('system/launcher/Start.ps1',START_PS1.encode())
            for name,text in texts.items():write(name,text.encode(),0o755 if name.endswith('.sh')else 0o644)
            write('LICENSE',(root/'LICENSE').read_bytes())
            notice=(launcher/'THIRD_PARTY_NOTICES.txt').read_bytes()+b'\n\nBundled application runtime notices and unmodified dependency license files:\nSee system/runtime/windows-x86_64/RUNTIME.json and system/runtime/linux-x86_64/RUNTIME.json.\nEvery listed runtime notice remains included at its original relative location.\nApplication source, included dependency sources and original notices: system/app/ScriptNeko-source.zip.\nGNU runtime sources/notices inside that archive: tools/vendor/numpy-gnu-runtime/README.md.\nScoped dependency review inside that archive: docs/licenses/OFFLINE_DEPENDENCY_REVIEW_1.0.0rc1.json.\nThese are exact technical bindings, not a legal or ownership guarantee.\n'
            if windows_only:
                notice=(launcher/'THIRD_PARTY_NOTICES.txt').read_bytes()+b'\n\n'+texts['SOURCE.txt'].encode()
            write('THIRD_PARTY_NOTICES.txt',notice)
            validate_names([*outer_hashes,'RELEASE.json'])
            outer=dict(format=4,version=version,distribution=distribution,application_root=APPLICATION_ROOT,
                targets=list(runtimes),runtimes=runtime_summaries,source_delivery=source_delivery,
                source_material=source_material,files=outer_hashes,legal_guarantee=False,release_review=release_review)
            info=zipfile.ZipInfo('RELEASE.json',(2020,1,1,0,0,0));info.create_system=3;info.external_attr=0o100644<<16
            output.writestr(info,json.dumps(outer,sort_keys=True,indent=2).encode())
        with pending.open('r+b')as stream:os.fsync(stream.fileno())
        os.link(pending,destination)
    return dict(distribution=distribution,version=version,source_files=len(hashes),installed_files=len(installed_hashes),files=len(outer_hashes),runtimes=runtime_summaries,
                bytes=destination.stat().st_size,sha256=file_hash(destination),legal_guarantee=False,release_review=release_review)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('output',type=Path);parser.add_argument('--windows-runtime',type=Path,required=True);parser.add_argument('--linux-runtime',type=Path,required=True);parser.add_argument('--launcher',type=Path,required=True);parser.add_argument('--source-root',type=Path,default=ROOT);parser.add_argument('--include-stock-copy-patcher',dest='include_distant_patcher',action='store_true',help='Include the reviewed optional stock-copy installers available in the source tree');args=parser.parse_args()
    print(json.dumps(build(args.output,args.windows_runtime,args.linux_runtime,args.launcher,root=args.source_root,include_distant_patcher=args.include_distant_patcher),indent=2))
