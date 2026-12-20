"""Build local, statically verified ZIPs of new game codecs and data profiles.

No plugin module/setup/provider is imported or run. Nothing is published.
An allowlist cannot prove authorship, licenses, or the absence of all secrets;
review every receipt and the distribution checklist before public release.
"""
import argparse
import ctypes
import errno
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile

ROOT = Path(__file__).absolute().parents[1]
sys.path.insert(0, str(ROOT))

from plugin_manifest import validate_manifest
from scriptneko.adapters.plugin_packages import inspect_archive, safe_member, unique_object
from scriptneko.adapters.plugin_source_archive import SOURCE_FILE_LIMITS, source_archive
from scriptneko.game_assets.catalog import HEADER_FIELDS, OPTIONAL_HEADER_FIELDS, read_profile_catalog
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.game_library.paths import (directory_entries, file_identity, open_readonly,
                                           pinned_directory, validated_local_root)
from scriptneko.plugin_layout import category_directories, plugin_directories

MAX_PLUGINS = 64
MAX_FILES = 256
MAX_DEPTH = 8
MAX_FILE_BYTES = 16 * 1024**2
MAX_PLUGIN_BYTES = 32 * 1024**2
MAX_BATCH_BYTES = 128 * 1024**2
RECEIPT = 'game-plugin-packages.json'
CODEC_CAPABILITIES = {'formats', 'archive_codecs', 'package_codecs', 'image_codecs'}
CODEC_RESOURCES = {
    'vn_alicesoft_system4': frozenset({'joint_ain_scope.json'}),
    'vn_kirikiri': frozenset({'seven_days_ja_choice_witnesses.json', 'seven_days_static_shapes.json'}),
    'vn_mgscript': frozenset({'compiled_contracts.json'}),
    'vn_narcissu_native': frozenset({'scope.json','authored_voices.json','PROVENANCE.json'}),
    'resource_tokyo_dark_short_png': frozenset({'short_png_roster.json'}),
    'resource_tokyo_dark_long_png': frozenset({'long_png_roster.json'}),
    'vn_tokyo_dark_selected': frozenset({'audited_short_png_slots.json'}),
    'vn_renpy_container': frozenset({
        'kindred_residual_ui_catalogue.json',
        'sekimeiya_choice_locations.json',
    }),
    'vn_unity_container': frozenset({
        'circus_startup_glyph_tiles.json',
        'circus_startup_glyph_OFL.txt',
        'coffee1_graphics_scope.json',
        'coffee2_graphics_scope.json',
        'corpse_factory_graphics_scope.json',
        'iffound_residual_scope.json',
        'investigations_all_assets_scope.json',
        'investigations_extended_rgba_scope.json',
        'investigations_first_case_facts.json',
        'investigations_legacy_empty.json',
        'investigations_localization_strings_scope.json',
        'investigations_message_widths.json',
        'investigations_rgba_scope.json',
        'letter_texture_scope.json',
        'opus_graphics_scope.json',
        'please_happy_scope.json',
        'seabed_graphics_scope.json',
        'somnium2_rgba_scope.json',
        'licenses/aclios-aaic-MIT.txt',
        'native/CRUNCH-LICENSE.txt',
        'native/THIRD_PARTY_NOTICES.txt',
    }),
}
OMITTED_RUNTIME_BINARIES = {'vn_unity_container': frozenset({'native/scriptneko_crunch.dll'})}
FORBIDDEN_PARTS = {'ref', 'refs', 'reference', 'references', 'assets', 'asset', 'data',
                   'fixtures', 'game', 'games', 'bin', 'vendor', 'node_modules',
                   'config.json', 'projects.json', 'secrets.json', 'credentials.json'}


def _identity(value):
    if (type(value) is not str or not re.fullmatch(r'[a-z][a-z0-9_-]{0,63}', value)
            or not any(value.startswith(prefix) and len(value) > len(prefix) for prefix in ('vn_', 'resource_', 'profile_'))):
        raise ValueError('Select only a new vn_* or resource_* codec or profile_* data package ID')
    safe_member(value)
    return value


def _read(root, name, maximum=None):
    maximum = MAX_FILE_BYTES if maximum is None else maximum
    with open_readonly(root, name, prevent_changes=True) as source:
        if os.fstat(source.fileno()).st_nlink != 1:
            raise ValueError('Package source files cannot be hard links')
        before = dict(file_identity(source))
        size = before['size']
        if not 0 <= size <= maximum:
            raise ValueError('Package source file exceeds its size budget')
        raw = source.read(size + 1)
        if len(raw) != size or dict(file_identity(source)) != before:
            raise ValueError('Package source changed while being read')
    try:
        text = raw.decode('utf-8-sig', errors='strict')
    except UnicodeError:
        raise ValueError('Package source files must be UTF-8 text, never binary payloads') from None
    if any(ord(char) < 32 and char not in '\r\n\t' for char in text):
        raise ValueError('Package source contains binary control bytes')
    return raw


def _files(root, manifest):
    allowed_json = {'plugin.json'} | {manifest[key] for key in ('game_profiles_file', 'game_profile_catalog')
                                     if key in manifest}
    allowed_resources = CODEC_RESOURCES.get(manifest['id'], ())
    unbundled = OMITTED_RUNTIME_BINARIES.get(manifest['id'], ())
    file_limit = SOURCE_FILE_LIMITS.get(manifest['id'], MAX_FILES)
    result, seen = [], set()
    nodes = 0

    def walk(folder, prefix, depth):
        nonlocal nodes
        for name, directory in directory_entries(folder, max_entries=file_limit * 2):
            nodes += 1
            if nodes > file_limit * 2:
                raise ValueError('Package source tree exceeds its entry budget')
            # Generated bytecode is never a release input. The directory entry
            # itself was checked for reparse/link attributes; no child is read.
            if directory and name == '__pycache__':
                continue
            if name.startswith('.') or name.casefold() in FORBIDDEN_PARTS:
                raise ValueError('Package contains an excluded private, reference, or asset path')
            relative = f'{prefix}/{name}' if prefix else name
            safe_member(relative)
            folded = relative.casefold()
            if folded in seen:
                raise ValueError('Package source paths collide')
            seen.add(folded)
            if directory:
                if depth >= MAX_DEPTH:
                    raise ValueError('Package source tree exceeds its depth budget')
                walk(folder / name, relative, depth + 1)
                continue
            if relative in unbundled:
                continue
            suffix = Path(name).suffix
            if not (suffix in {'.py', '.md'} or relative in allowed_json or relative in allowed_resources
                    or relative in {'LICENSE', 'REFERENCE-MIT.txt', 'requirements.txt'}):
                raise ValueError('Package contains a file outside the source allowlist')
            if manifest['id'].startswith('profile_') and (suffix == '.py' or relative == 'requirements.txt'):
                raise ValueError('Data-only profile packages cannot include Python code or dependencies')
            result.append(relative)
            if len(result) > file_limit:
                raise ValueError('Package contains too many source files')
    walk(root, '', 0)
    if not {'plugin.json', 'README.md', 'LICENSE'} <= set(result):
        raise ValueError('Every package requires root plugin.json, README.md and LICENSE')
    return tuple(sorted(result))


def _manifest(raw, identity):
    value = json.loads(raw.decode('utf-8'), object_pairs_hook=unique_object,
                       parse_constant=lambda _: (_ for _ in ()).throw(ValueError('Non-finite JSON')))
    validate_manifest(value)
    if value['id'] != identity:
        raise ValueError('Package directory and manifest identities differ')
    if identity.startswith('profile_'):
        if 'game_profiles_file' not in value or value['capabilities'] != ['game_profiles']:
            raise ValueError('profile_* packages must be inert game_profiles_file bundles')
    elif not value['capabilities'] or set(value['capabilities']) - CODEC_CAPABILITIES:
        raise ValueError('vn_* and resource_* packages may declare only source/image/archive/package codecs')
    return value


def _verify(payload, files, manifest):
    with tempfile.TemporaryDirectory(prefix='scriptneko-game-plugin-check-') as temporary:
        target = Path(temporary).absolute() / 'unpacked'
        checked = inspect_archive(payload, target)
        if checked != manifest:
            raise ValueError('Host ZIP inspection returned a different manifest')
        for name, raw in files.items():
            if _read(target, name) != raw:
                raise ValueError('Host ZIP extraction changed a package source file')
        if 'game_profile_catalog' in manifest:
            catalog = read_profile_catalog({'path': target, 'manifest': manifest})
            if 'game_profiles_file' in manifest:
                profiles = read_profile_bundle(target, manifest)
                expected = {profile.profile_id: {key: getattr(profile, key)
                    for key in HEADER_FIELDS + OPTIONAL_HEADER_FIELDS if getattr(profile, key) is not None}
                    for profile in profiles}
                actual = {key: {field: row[field] for field in HEADER_FIELDS + OPTIONAL_HEADER_FIELDS if field in row}
                          for key, row in catalog.items()}
                if actual != expected:
                    raise ValueError('Profile catalog disagrees with canonical profile data')


def _package(directory, identity):
    root = validated_local_root(directory)
    with pinned_directory(root):
        manifest_raw = _read(root, 'plugin.json', 1024**2)
        manifest = _manifest(manifest_raw, identity)
        files, total = {}, 0
        for name in _files(root, manifest):
            raw = _read(root, name)
            total += len(raw)
            if total > MAX_PLUGIN_BYTES:
                raise ValueError('Expanded package exceeds 32 MiB')
            files[name] = raw
        if files['plugin.json'] != manifest_raw:
            raise ValueError('Manifest changed while selecting package sources')
        if any(not files[name].strip() for name in ('LICENSE', 'README.md')):
            raise ValueError('Package license and README must be nonempty')
    payload = source_archive(identity, files)
    if len(payload) > MAX_PLUGIN_BYTES:
        raise ValueError('ZIP package exceeds 32 MiB')
    _verify(payload, files, manifest)
    filename = identity + '-' + manifest['version'] + '.zip'
    safe_member(filename)
    receipt = {'id': identity, 'version': manifest['version'], 'capabilities': manifest['capabilities'],
               'data_only': 'game_profiles_file' in manifest, 'archive': filename,
               'size': len(payload), 'sha256': sha256(payload).hexdigest(),
               'expanded_size': total, 'host_zip_inspected': True,
               'files': [{'path': name, 'size': len(raw), 'sha256': sha256(raw).hexdigest()}
                         for name, raw in files.items()]}
    return payload, receipt


def new_profile_destination(root, identity):
    """Keep local, optional installs flat without shadowing a bundled profile."""
    destination = root / _identity(identity)
    if destination.exists():
        raise FileExistsError(destination)
    existing = plugin_directories(root).get(identity)
    if existing is not None:
        raise FileExistsError(existing)
    return destination


def _publish_stage(stage, destination):
    """Atomically expose the complete batch without replacing any destination."""
    validated_local_root(stage)
    if os.name == 'nt':
        # Windows rename refuses an existing destination, including an empty
        # directory. A separate exists() check cannot provide that guarantee.
        os.rename(stage, destination)
        return
    # POSIX rename may replace an existing empty directory. Linux provides an
    # explicit atomic no-replace operation; never fall back to unsafe rename.
    # https://man7.org/linux/man-pages/man2/rename.2.html
    library = ctypes.CDLL(None, use_errno=True)
    rename = getattr(library, 'renameat2', None)
    if rename is None:
        raise OSError(errno.ENOTSUP, 'Atomic directory publication without replacement is unavailable')
    rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    rename.restype = ctypes.c_int
    if rename(-100, os.fsencode(stage), -100, os.fsencode(destination), 1) != 0:  # AT_FDCWD / RENAME_NOREPLACE
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code))


def build_packages(destination, *, plugin_root=ROOT / 'plugins', only=None):
    """Build a new local output folder; reject existing destinations, never publish.

    ``plugin_root`` is an internal test seam. CLI always uses this repo's plugins.
    All source files are admitted/read through host handles rejecting links and
    reparse points. A complete private stage is atomically renamed without
    replacing a destination, including one created after initial admission.
    """
    root = validated_local_root(Path(plugin_root).absolute())
    destination = Path(destination).absolute()
    parent = validated_local_root(destination.parent)
    safe_member(destination.name)
    if destination.exists() or destination.is_symlink() or destination.is_relative_to(root):
        raise ValueError('Choose a new destination directory outside the plugin source tree')
    # Keep the bounded, no-link scan for flat and categorized packages.
    # Missing manifests must fail default selection instead of silently vanishing.
    candidates = {name for folder in (root, *category_directories(root))
                  for name, directory in directory_entries(folder, max_entries=4096) if directory}
    directories = plugin_directories(root)
    if only is None:
        names = candidates | directories.keys()
        selected = sorted(name for name in names if name.startswith(('vn_', 'resource_', 'profile_')))
    else:
        if (type(only) not in (list, tuple) or not only or any(type(item) is not str for item in only)
                or len(set(only)) != len(only)):
            raise ValueError('Selected plugin IDs must be a nonempty unique list')
        selected = sorted(only)
    if not 1 <= len(selected) <= MAX_PLUGINS:
        raise ValueError('Select between 1 and 64 new game plugin packages')
    outputs, receipts, total = [], [], 0
    for identity in selected:
        if _identity(identity) not in directories:
            raise ValueError('Selected game plugin ID was not found')
        payload, receipt = _package(directories[identity], identity)
        total += len(payload)
        if total > MAX_BATCH_BYTES:
            raise ValueError('Package batch exceeds 128 MiB')
        outputs.append((receipt['archive'], payload))
        receipts.append(receipt)
    result = {'schema_version': 1, 'kind': 'local-game-plugin-source-packages', 'plugins': receipts,
              'published': False, 'plugin_code_executed': False,
              'review_required': 'Review authorship, licenses, secrets, format/protection gates and edition scope before GitHub distribution'}
    outputs.append((RECEIPT, (json.dumps(result, ensure_ascii=False, indent=2) + '\n').encode('utf-8')))
    with pinned_directory(parent):
        stage = Path(tempfile.mkdtemp(prefix='.game-plugin-packages-', dir=parent))
        try:
            with pinned_directory(stage):
                for name, raw in outputs:
                    with (stage / name).open('xb') as target:
                        if target.write(raw) != len(raw):
                            raise OSError('Incomplete package output write')
                        target.flush()
                        os.fsync(target.fileno())
            _publish_stage(stage, destination)
        finally:
            if stage.exists():
                checked = validated_local_root(stage)
                # Cleanup authority is only the private directory created by
                # this call, within the already pinned explicit parent.
                if (checked.parent != parent or not checked.name.startswith('.game-plugin-packages-')
                        or checked.resolve().parent != parent.resolve()):
                    raise ValueError('Private package stage moved outside its expected parent')
                shutil.rmtree(checked)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--destination', type=Path, required=True, help='New local output directory; its parent must exist')
    parser.add_argument('--plugin', action='append', help='Only this vn_*, resource_* or profile_* ID; repeatable')
    args = parser.parse_args(argv)
    try:
        result = build_packages(args.destination, only=args.plugin)
    except (OSError, ValueError, TypeError, RecursionError) as error:
        print('Package build refused: ' + type(error).__name__ + '. Check source allowlist, manifests, paths and limits.', file=sys.stderr)
        return 1
    print(f"Created {len(result['plugins'])} verified local ZIPs and {RECEIPT}; nothing published")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
