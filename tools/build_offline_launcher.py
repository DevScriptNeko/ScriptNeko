"""Build the windowed application launcher with the reviewed Windows toolchain.
SPDX-License-Identifier: GPL-3.0-only
"""
from pathlib import Path
import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib

from build_game_patcher import build_environment, build_windows_executable, third_party_notices
from offline_launcher import LAUNCHER_SOURCE_FILES
from offline_splash import WIDTH, HEIGHT

ROOT=Path(__file__).resolve().parents[1]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def pe_subsystem(path):
    import struct
    raw=Path(path).read_bytes()
    if raw[:2]!=b'MZ':raise ValueError('Launcher is not a Windows PE')
    pe=struct.unpack_from('<I',raw,0x3c)[0]
    if raw[pe:pe+4]!=b'PE\0\0':raise ValueError('Invalid PE signature')
    return struct.unpack_from('<H',raw,pe+24+68)[0]


def create_icon(root=ROOT):
    """Explicit developer-only offline SVG conversion; never runs at startup."""
    root=Path(root).resolve()
    subprocess.run([sys.executable,'-B',str(root/'tools/derive_brand_logo.py'),'--check'],cwd=root,check=True)
    subprocess.run([sys.executable,'-B',str(root/'tools/derive_brand_logo.py'),'--variant','mascot','--check'],cwd=root,check=True)
    subprocess.run(['node',str(root/'tools/build_launcher_assets.cjs')],cwd=root,check=True)
    return json.loads((root/'tools/launcher_assets/PROVENANCE.json').read_text('utf8'))


def version_resource(root=ROOT):
    """Embed the application version from the same pinned source as packaging."""
    value=tomllib.loads((Path(root)/'pyproject.toml').read_text('utf8'))['project']['version']
    if not isinstance(value,str)or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9.+_-]{0,63}',value):
        raise ValueError('Invalid application version')
    return value,(json.dumps({'version':value},ensure_ascii=True,separators=(',',':'))+'\n').encode('utf8')


def explorer_version(value):
    """Render a PE VERSIONINFO with the same version displayed by the splash."""
    match = re.fullmatch(r'(\d+)\.(\d+)\.(\d+)(?:(rc|a|b|\.dev)(\d+))?', value)
    if not match:
        raise ValueError('Expected a three-part release, prerelease or development version')
    numbers = tuple(int(match[i] or '0') for i in (1, 2, 3, 5))
    if max(numbers) > 65535:
        raise ValueError('Version components must fit Windows unsigned 16-bit integers')
    flags = 2 if match[4] else 0
    fields = {'FileDescription': 'ScriptNeko', 'ProductName': 'ScriptNeko',
              'InternalName': 'ScriptNeko', 'OriginalFilename': 'ScriptNeko.exe',
              'ProductVersion': value, 'FileVersion': value}
    strings = ','.join(f'StringStruct({key!r}, {text!r})' for key, text in fields.items())
    return (f'VSVersionInfo(ffi=FixedFileInfo(filevers={numbers}, prodvers={numbers}, '
            f'mask=63, flags={flags}, OS=262148, fileType=1, subtype=0, date=(0, 0)), '
            f"kids=[StringFileInfo([StringTable('040904B0', [{strings}])]), "
            "VarFileInfo([VarStruct('Translation', [1033, 1200])])])\n")


def build(destination, root=ROOT):
    root=Path(root).resolve();destination=Path(destination).resolve()
    if sys.platform!='win32':raise ValueError('Build the actual Windows launcher on Windows')
    if destination.exists():raise FileExistsError('Choose a new launcher output directory')
    environment=build_environment(root)
    entry=root/'tools/offline_launcher.py';builder=root/'tools/build_offline_launcher.py'
    pins={name:digest(root/name)for name in LAUNCHER_SOURCE_FILES}
    version,version_bytes=version_resource(root)
    icon=root/'tools/launcher_assets/scriptneko.ico'
    provenance=json.loads((root/'tools/launcher_assets/PROVENANCE.json').read_text(encoding='utf8'))
    if (provenance.get('schema_version')!=2 or provenance.get('source')!='appearance/neko/logo.svg' or
            provenance.get('source_sha256')!=digest(root/'appearance/neko/logo.svg') or
            provenance.get('display_source')!='appearance/neko/logo-transparent.svg' or
            provenance.get('display_source_sha256')!=digest(root/'appearance/neko/logo-transparent.svg') or
            provenance.get('derivation',{}).get('source_sha256')!=digest(root/'tools/derive_brand_logo.py') or
            provenance.get('png')!='tools/launcher_assets/scriptneko-icon.png' or
            provenance.get('png_sha256')!=digest(root/'tools/launcher_assets/scriptneko-icon.png') or
            provenance.get('mascot',{}).get('source_sha256')!=digest(root/'appearance/neko/logo-mascot.svg') or
            provenance.get('mascot',{}).get('png_sha256')!=digest(root/'tools/launcher_assets/scriptneko-mascot.png') or
            provenance.get('converter',{}).get('source_sha256')!=digest(root/'tools/build_launcher_assets.cjs') or
            provenance.get('icon_sha256')!=digest(icon)):
        raise ValueError('Review launcher icon provenance after any asset change')
    # Same actual Python and PyInstaller build as the audited patcher. All
    # original license bytes and the bootloader distribution exception remain.
    notices=third_party_notices(root).replace(b'ScriptNeko patcher',b'ScriptNeko application launcher').replace(b'original patcher code',b'original launcher code')
    with tempfile.TemporaryDirectory(prefix='scriptneko-launcher-build-')as directory:
        work=Path(directory)
        version_path=work/'scriptneko-version.json';version_path.write_bytes(version_bytes)
        version_file=work/'windows-version.txt'
        version_file.write_text(explorer_version(version), encoding='utf8')
        args=[sys.executable,'-m','PyInstaller','--noconfirm','--clean','--windowed','--onefile','--noupx','--name','ScriptNeko',
            '--version-file',str(version_file),
            '--icon',str(icon),'--add-data',str(icon)+';.',
            '--add-data',str(root/'tools/launcher_assets/scriptneko-mascot.png')+';.',
            '--add-data',str(version_path)+';.',
            '--distpath',str(work/'dist'),'--workpath',str(work/'work'),'--specpath',str(work/'spec'),str(entry)]
        build_windows_executable(args, root, work)
        built=work/'dist/ScriptNeko.exe'
        if pe_subsystem(built)!=2:raise ValueError('Launcher must use the Windows GUI subsystem')
        from PyInstaller.archive.readers import CArchiveReader
        if CArchiveReader(str(built)).extract('scriptneko-version.json')!=version_bytes:
            raise ValueError('Application version resource differs from pinned pyproject.toml')
        import pefile
        with pefile.PE(str(built)) as pe:
            attributes = {key: value for group in pe.FileInfo for block in group
                          for table in getattr(block, 'StringTable', ()) for key, value in table.entries.items()}
        if any(attributes.get(key) != version.encode() for key in (b'ProductVersion', b'FileVersion')):
            raise ValueError('Explorer version differs from pinned pyproject.toml')
        for name,expected in pins.items():
            if digest(root/name)!=expected:raise ValueError('Launcher source changed during build')
        destination.mkdir(parents=True)
        shutil.copyfile(built,destination/'ScriptNeko.exe')
        (destination/'THIRD_PARTY_NOTICES.txt').write_bytes(notices)
        receipt=dict(format=2,platform='windows-x86_64',environment=environment,source_files=pins,
            executable_sha256=digest(destination/'ScriptNeko.exe'),notices_sha256=digest(destination/'THIRD_PARTY_NOTICES.txt'),
            source_delivery='Exact editable sources and build requirements accompany the complete distribution under system/app. Not a separate source-code product.',
            console=False,windows_subsystem=2,normal_child_console=False,
            splash_backend='win32-gdi',readiness='owned-child-cli-milestone-and-healthz',
            splash_renderer='windows-gdiplus-cached-supersampled-scene-with-native-alpha-edge',
            splash_presentation='update-layered-window-premultiplied-alpha',
            splash_static_supersampling=2,
            splash_artwork_sha256=digest(root/'tools/launcher_assets/scriptneko-mascot.png'),
            splash_svg_sha256=digest(root/'appearance/neko/logo-mascot.svg'),
            logical_splash_dimensions=[WIDTH,HEIGHT],
            application_version=version,version_source_sha256=pins['pyproject.toml'],
            version_resource_sha256=hashlib.sha256(version_bytes).hexdigest(),
            icon_sha256=digest(icon),icon_svg_sha256=digest(root/'appearance/neko/logo.svg'),
            icon_display_svg_sha256=digest(root/'appearance/neko/logo-transparent.svg'),
            icon_png_sha256=digest(root/'tools/launcher_assets/scriptneko-icon.png'),network_downloader=False)
        (destination/'launcher.json').write_text(json.dumps(receipt,indent=2)+'\n',encoding='utf8')
    return receipt


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output',type=Path,nargs='?');parser.add_argument('--refresh-icon',action='store_true')
    args=parser.parse_args()
    if args.refresh_icon:print(json.dumps(create_icon(),indent=2))
    elif args.output:print(json.dumps(build(args.output),indent=2))
    else:parser.error('Choose output directory or --refresh-icon')
