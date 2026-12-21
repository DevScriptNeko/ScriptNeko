"""Build the trusted standalone offline runtime (never package project data)."""
from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import ssl
import struct
import subprocess
import sys
import tempfile
from zipfile import ZipFile, BadZipFile
from zipfile import ZipInfo, ZIP_DEFLATED
from io import BytesIO
import zlib


ROOT = Path(__file__).resolve().parent.parent
# The extracted corresponding-source archive is independently buildable; it
# does not require installing the complete ScriptNeko web application.
sys.path.insert(0, str(ROOT / 'src'))
from scriptneko.game_patches import RUNTIME_VERSION
from scriptneko.game_patches.source_delivery import (
    SOURCE_FILES, SOURCE_NAME, RESOURCE_DIRECTORY, MAX_SOURCE_BYTES,
    BRAND_FILES, BRAND_RESOURCE_DIRECTORY,
    evidence, source_fingerprint, validate_source_bundle,
)

PYINSTALLER_VERSION = '6.22.3'
EXE_NAME = 'ScriptNekoPatcher.exe'


def build_windows_executable(command, root, work):
    """Build for Windows 10+ using the UCRT provided by Windows Update."""
    # Do not let a developer's PATH inject UCRT files into a frozen app.
    # Generate the spec with the pinned PyInstaller, then filter its binary TOC.
    from PyInstaller.archive.readers import CArchiveReader

    work = Path(work)
    name = command[command.index('--name') + 1]
    options = command[3:]
    for flag in ('--distpath', '--workpath'):
        start = options.index(flag)
        del options[start:start + 2]
    for flag in ('--noconfirm', '--clean'):
        options.remove(flag)
    env = dict(os.environ)
    env.pop('PYTHONPATH', None)
    env['PATH'] = os.pathsep.join((sys.base_prefix, str(Path(sys.base_prefix) / 'DLLs'),
                                  str(Path(env['SYSTEMROOT']) / 'System32'), env['SYSTEMROOT']))
    subprocess.run([sys.executable, '-m', 'PyInstaller.utils.cliutils.makespec', *options],
                   cwd=root, env=env, check=True)
    spec = work / 'spec' / (name + '.spec')
    recipe = spec.read_text(encoding='utf-8')
    marker = 'pyz = PYZ(a.pure)'
    if recipe.count(marker) != 1:
        raise RuntimeError('Review the pinned PyInstaller spec format before rebuilding')
    system_files = ('api-ms-win-', 'ucrtbase.dll')
    rule = f'a.binaries = [row for row in a.binaries if not row[0].lower().startswith({system_files!r})]'
    spec.write_text(recipe.replace(marker, rule + '\n' + marker), encoding='utf-8')
    subprocess.run([sys.executable, '-m', 'PyInstaller', '--noconfirm', '--clean',
                    '--distpath', str(work / 'dist'), '--workpath', str(work / 'work'), str(spec)],
                   cwd=root, env=env, check=True)
    archive = CArchiveReader(str(work / 'dist' / (name + '.exe')))
    if any(Path(item).name.lower().startswith(system_files) for item in archive.toc):
        raise RuntimeError('The executable must use the system UCRT on Windows 10 or later')


def build_environment(root=ROOT):
    dependencies = {}
    for line in (Path(root) / 'tools/game-patcher/requirements.txt').read_text('utf-8').splitlines():
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        if line.count('==') != 1:
            raise RuntimeError('Standalone build requirements must use exact pins')
        name, expected = line.split('==')
        if importlib.metadata.version(name) != expected:
            raise RuntimeError('Install the pinned standalone build requirements before rebuilding')
        dependencies[name] = expected
    if sys.version_info[:3] != (3, 14, 8):
        raise RuntimeError('Use CPython 3.14.8 for this reviewed Windows runtime')
    return {'python': sys.version.split()[0], 'platform': 'windows-x86_64',
            'build_dependencies': dependencies}


def create_source_bundle(root, notices, environment):
    """Freeze an explicit source closure, never a recursive repository snapshot."""
    root = Path(root).resolve()
    files = {}
    for name in SOURCE_FILES:
        source = root / name
        if source.is_symlink() or not source.resolve().is_relative_to(root) or not source.is_file():
            raise RuntimeError('A patcher source file is missing or unsafe')
        files[name] = source.read_bytes()
    files['THIRD_PARTY_LICENSES.txt'] = notices
    manifest = {'format': 1, 'runtime_version': RUNTIME_VERSION,
                'source_fingerprint': source_fingerprint(root), 'build_environment': environment,
                'files': {name: evidence(raw) for name, raw in sorted(files.items())}}
    files['SOURCE_MANIFEST.json'] = json.dumps(manifest, ensure_ascii=False, sort_keys=True,
                                              indent=2).encode('utf-8') + b'\n'
    result = BytesIO()
    with ZipFile(result, 'w', compression=ZIP_DEFLATED, compresslevel=9) as archive:
        for name, raw in sorted(files.items()):
            entry = ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            entry.compress_type = ZIP_DEFLATED
            archive.writestr(entry, raw, compresslevel=9)
    raw = result.getvalue()
    if len(raw) > MAX_SOURCE_BYTES:
        raise RuntimeError('Standalone corresponding source exceeded its reviewed size limit')
    validate_source_bundle(raw, evidence(raw))
    return raw


def verify_embedded_source(executable, expected):
    """Check the actual frozen resource, not merely the input staging file."""
    from PyInstaller.archive.readers import CArchiveReader
    archive = CArchiveReader(str(executable))
    matches = [name for name in archive.toc
               if name.replace('\\', '/') == RESOURCE_DIRECTORY + '/' + SOURCE_NAME]
    if len(matches) != 1 or evidence(archive.extract(matches[0])) != expected:
        raise RuntimeError('The built executable does not contain its exact corresponding source')


def verify_embedded_brand(executable, root=ROOT):
    """Prove both Tk resources and every Windows icon image match their source."""
    import pefile
    from PyInstaller.archive.readers import CArchiveReader
    archive = CArchiveReader(str(executable))
    for name in BRAND_FILES:
        resource = BRAND_RESOURCE_DIRECTORY + '/' + Path(name).name
        matches = [key for key in archive.toc if key.replace('\\', '/') == resource]
        if len(matches) != 1 or archive.extract(matches[0]) != (Path(root) / name).read_bytes():
            raise RuntimeError('The built executable has missing or changed window artwork')
    icon = (Path(root) / BRAND_FILES[0]).read_bytes()
    reserved, kind, count = struct.unpack_from('<HHH', icon)
    if reserved != 0 or kind != 1 or count != 7:
        raise RuntimeError('The reviewed ScriptNeko icon must contain seven images')
    expected = []
    for index in range(count):
        at = 6 + index * 16
        size, offset = struct.unpack_from('<II', icon, at + 8)
        expected.append((icon[at:at + 12], icon[offset:offset + size]))
    with pefile.PE(str(executable), fast_load=True) as pe:
        pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY['IMAGE_DIRECTORY_ENTRY_RESOURCE']])
        resources = {}
        for section in pe.DIRECTORY_ENTRY_RESOURCE.entries:
            if section.id in (3, 14):  # RT_ICON and RT_GROUP_ICON
                entries = {}
                for entry in section.directory.entries:
                    languages = entry.directory.entries
                    if len(languages) != 1:
                        raise RuntimeError('Unexpected Windows icon resource languages')
                    data = languages[0].data.struct
                    entries[entry.id] = pe.get_data(data.OffsetToData, data.Size)
                resources[section.id] = entries
        if len(resources.get(14, {})) != 1 or len(resources.get(3, {})) != count:
            raise RuntimeError('The executable does not contain the reviewed icon group')
        group = next(iter(resources[14].values()))
        if group[:6] != icon[:6] or len(group) != 6 + count * 14:
            raise RuntimeError('The executable icon directory changed')
        for index, (metadata, pixels) in enumerate(expected):
            at = 6 + index * 14
            image_id = struct.unpack_from('<H', group, at + 12)[0]
            if group[at:at + 12] != metadata or resources[3].get(image_id) != pixels:
                raise RuntimeError('The executable icon image differs from ScriptNeko artwork')


def vendor_notices(root=ROOT):
    directory = Path(root) / 'tools/vendor/game-patcher-licenses'
    manifest = json.loads((directory / 'manifest.json').read_text('utf-8'))
    if manifest.get('schema_version') != 1 or manifest.get('runtime_versions', {}).get('openssl') != ssl.OPENSSL_VERSION or manifest.get('runtime_versions', {}).get('zlib') != zlib.ZLIB_RUNTIME_VERSION:
        raise RuntimeError('Review vendored notices for the current runtime dependency versions')
    for name, expected in manifest['dll_sha256'].items():
        if Path(name).name != name or hashlib.sha256((Path(sys.base_prefix) / 'DLLs' / name).read_bytes()).hexdigest() != expected:
            raise RuntimeError('Runtime dependency DLL changed; review vendor notice provenance')
    result = []
    for entry in manifest['files']:
        if Path(entry['file']).name != entry['file']:
            raise RuntimeError('Invalid vendor notice path')
        raw = (directory / entry['file']).read_bytes()
        if len(raw) != entry['size'] or hashlib.sha256(raw).hexdigest() != entry['sha256']:
            raise RuntimeError('Vendor notice checksum mismatch')
        result.append((entry['component'] + ' ' + entry['version'] + '\nSource: ' + entry['url'], raw.decode('utf-8')))
    return result


def third_party_notices(root=ROOT):
    """Collect original notices from the exact locally bundled dependencies."""
    base = Path(sys.base_prefix)
    python_notice = (base / 'LICENSE.txt').read_text(encoding='utf-8')
    distribution = importlib.metadata.distribution('pyinstaller')
    copying = next(item for item in distribution.files
                   if str(item).replace('\\', '/').endswith('.dist-info/licenses/COPYING.txt'))
    pyinstaller_notice = distribution.locate_file(copying).read_text(encoding='utf-8')
    raster_notices = {}
    # The pinned Python 3.14 Windows runtime embeds Tcl/Tk scripts and their
    # notices in ZIPFS archives appended to the actual bundled DLLs.
    for library in sorted((base / 'DLLs').glob('tcl*.dll')):
        try:
            with ZipFile(library) as archive:
                for name, entry in (('Tcl', 'tcl_library/license.terms'), ('Tk', 'tk_library/license.terms')):
                    if entry in archive.namelist():
                        if archive.getinfo(entry).file_size > 128 * 1024:
                            raise RuntimeError('Unexpected Tcl/Tk notice size')
                        raster_notices[name] = archive.read(entry).decode('utf-8')
        except BadZipFile:
            continue
    if set(raster_notices) != {'Tcl', 'Tk'}:
        raise RuntimeError('The bundled Tcl/Tk license notices were not found')
    sections = [
                ('ScriptNeko original patcher code — GPL-3.0-only',
                 'Original ScriptNeko patcher code is licensed under GPL-3.0-only.\n'
                 'Third-party components retain their own licenses below.\n\n'
                 + (Path(root) / 'LICENSE').read_text(encoding='utf-8')),
                ('ScriptNeko licensing and source distribution policy',
                 (Path(root) / 'LICENSING.md').read_text(encoding='utf-8')),
                ('Python ' + sys.version.split()[0], python_notice),
                ('Microsoft Visual C++ runtime for Windows x64',
                 'The Microsoft runtime components are copyright Microsoft Corporation. '
                 'The Windows program uses VCRUNTIME140.dll and may include VCRUNTIME140_1.dll. '
                 'The offline application also includes separate MSVCP140.dll copies supplied '
                 'by NumPy and llvmlite, with the original wheel filenames. '
                 'The Microsoft Distributable Code conditions in the Python notice above '
                 'also apply to the Microsoft runtime files. Use these files on Windows only. '
                 'Preserve all notices and require downstream distributors and users to '
                 'accept the same protections. These conditions apply only to Microsoft '
                 'components. See https://learn.microsoft.com/visualstudio/releases/2022/redistribution '
                 'and https://visualstudio.microsoft.com/license-terms/vs2022-ga-community/.'),
                ('Tcl', raster_notices['Tcl']), ('Tk', raster_notices['Tk']),
                ('PyInstaller ' + PYINSTALLER_VERSION + ' (including bootloader exception)', pyinstaller_notice)]
    sections.extend(vendor_notices(root))
    return ('ScriptNeko patcher — project license and third-party notices\n\n' +
            '\n\n'.join('=' * 72 + '\n' + name + '\n' + '=' * 72 + '\n\n' + content.strip()
                           for name, content in sections) + '\n').encode('utf-8')


def refresh_notices(destination, root=ROOT):
    """Refresh attribution only; never replace or recompile a verified EXE."""
    destination = Path(destination)
    receipt_path = destination / 'runtime.json'
    receipt = json.loads(receipt_path.read_text('utf-8'))
    executable = (destination / EXE_NAME).read_bytes()
    if (receipt.get('schema_version') != 1 or receipt.get('runtime_version') != RUNTIME_VERSION
            or receipt.get('executable') != EXE_NAME or receipt.get('source_fingerprint') != source_fingerprint(root)
            or receipt.get('size') != len(executable) or receipt.get('sha256') != hashlib.sha256(executable).hexdigest()):
        raise RuntimeError('The existing runtime must match its sources and executable receipt')
    notices = third_party_notices(root)
    # The notices are also carried inside the frozen corresponding source.
    # A changed notice requires a new EXE, not an independent sidecar update.
    if receipt.get('source_bundle') != SOURCE_NAME:
        raise RuntimeError('Rebuild the runtime with embedded corresponding source first')
    source_raw = (destination / SOURCE_NAME).read_bytes()
    manifest = validate_source_bundle(source_raw, {
        'size': receipt['source_bundle_size'], 'sha256': receipt['source_bundle_sha256']})
    if (manifest['source_fingerprint'] != receipt['source_fingerprint']
            or manifest['files']['THIRD_PARTY_LICENSES.txt'] != evidence(notices)):
        raise RuntimeError('Notices changed; rebuild the executable and its corresponding source')
    receipt.update(license_size=len(notices), license_sha256=hashlib.sha256(notices).hexdigest())
    license_temp = destination / 'THIRD_PARTY_LICENSES.txt.pending'
    receipt_temp = destination / 'runtime.json.pending'
    try:
        with license_temp.open('xb') as stream:
            stream.write(notices)
            stream.flush()
            os.fsync(stream.fileno())
        with receipt_temp.open('x', encoding='utf-8') as stream:
            json.dump(receipt, stream, indent=2, sort_keys=True)
            stream.write('\n')
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(license_temp, destination / 'THIRD_PARTY_LICENSES.txt')
        os.replace(receipt_temp, receipt_path)
    finally:
        license_temp.unlink(missing_ok=True)
        receipt_temp.unlink(missing_ok=True)
    return receipt


def build(destination, root=ROOT):
    root, destination = Path(root).resolve(), Path(destination).resolve()
    if sys.platform != 'win32':
        raise RuntimeError('The Windows installer must be built on Windows')
    if sys.maxsize <= 2**32:
        raise RuntimeError('The Windows installer requires a 64-bit Python build')
    if importlib.metadata.version('pyinstaller') != PYINSTALLER_VERSION:
        raise RuntimeError('Install the pinned PyInstaller version ' + PYINSTALLER_VERSION)
    fingerprint = source_fingerprint(root)
    notices = third_party_notices(root)
    environment = build_environment(root)
    source_raw = create_source_bundle(root, notices, environment)
    source_evidence = evidence(source_raw)
    destination.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='scriptneko-patcher-build-') as temporary:
        work = Path(temporary)
        source_directory = work / RESOURCE_DIRECTORY
        source_directory.mkdir()
        (source_directory / SOURCE_NAME).write_bytes(source_raw)
        (source_directory / 'source.json').write_text(json.dumps({
            'format': 1, 'runtime_version': RUNTIME_VERSION, **source_evidence}, sort_keys=True), 'utf-8')
        command = [sys.executable, '-m', 'PyInstaller', '--noconfirm', '--clean', '--onefile',
                   '--windowed', '--noupx', '--name', EXE_NAME.removesuffix('.exe'),
                   '--icon', str(root / BRAND_FILES[0]),
                   # scriptneko.__init__ exposes the optional web-app factory.
                   # It is never invoked by this runtime; do not let static
                   # analysis pull Flask, AI providers or the host server in.
                   '--exclude-module', 'scriptneko.bootstrap',
                   '--exclude-module', 'scriptneko.platform_requirements',
                   '--add-data', str(source_directory) + ':' + RESOURCE_DIRECTORY,
                   *[argument for name in BRAND_FILES for argument in
                     ('--add-data', str(root / name) + ':' + BRAND_RESOURCE_DIRECTORY)],
                   '--paths', str(root / 'src'), '--distpath', str(work / 'dist'),
                   '--workpath', str(work / 'work'), '--specpath', str(work / 'spec'),
                   str(root / 'tools/game_patcher_entry.py')]
        build_windows_executable(command, root, work)
        if source_fingerprint(root) != fingerprint:
            raise RuntimeError('Runtime sources changed during compilation; rebuild after edits finish')
        built = work / 'dist' / EXE_NAME
        verify_embedded_source(built, source_evidence)
        verify_embedded_brand(built, root)
        executable = built.read_bytes()
        if not executable.startswith(b'MZ'):
            raise RuntimeError('Built runtime is not a Windows executable')
        receipt = {'schema_version': 1, 'runtime_version': RUNTIME_VERSION,
                   'platform': 'windows-x86_64', 'executable': EXE_NAME,
                   'size': len(executable), 'sha256': hashlib.sha256(executable).hexdigest(),
                   'source_fingerprint': fingerprint, 'pyinstaller_version': PYINSTALLER_VERSION,
                   'source_bundle': SOURCE_NAME, 'source_bundle_size': source_evidence['size'],
                   'source_bundle_sha256': source_evidence['sha256'],
                   'license_size': len(notices), 'license_sha256': hashlib.sha256(notices).hexdigest()}
        # Each file is published atomically. A transient mismatched pair is
        # rejected by the package builder's receipt/hash check.
        binary_temp = destination / (EXE_NAME + '.pending')
        license_temp = destination / 'THIRD_PARTY_LICENSES.txt.pending'
        source_temp = destination / (SOURCE_NAME + '.pending')
        receipt_temp = destination / 'runtime.json.pending'
        try:
            with binary_temp.open('xb') as stream:
                stream.write(executable)
                stream.flush()
                os.fsync(stream.fileno())
            with license_temp.open('xb') as stream:
                stream.write(notices)
                stream.flush()
                os.fsync(stream.fileno())
            with source_temp.open('xb') as stream:
                stream.write(source_raw)
                stream.flush()
                os.fsync(stream.fileno())
            with receipt_temp.open('x', encoding='utf-8') as stream:
                json.dump(receipt, stream, indent=2, sort_keys=True)
                stream.write('\n')
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(binary_temp, destination / EXE_NAME)
            os.replace(license_temp, destination / 'THIRD_PARTY_LICENSES.txt')
            os.replace(source_temp, destination / SOURCE_NAME)
            os.replace(receipt_temp, destination / 'runtime.json')
        finally:
            binary_temp.unlink(missing_ok=True)
            license_temp.unlink(missing_ok=True)
            source_temp.unlink(missing_ok=True)
            receipt_temp.unlink(missing_ok=True)
    return receipt


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT / 'static/runtime/game-patcher')
    parser.add_argument('--refresh-notices', action='store_true')
    args = parser.parse_args()
    print(json.dumps((refresh_notices if args.refresh_notices else build)(args.output), sort_keys=True))
