"""Installed Steam candidates from registry, library VDF and ACF metadata."""
from pathlib import Path
import re

from .metadata import MAX_METADATA_BYTES, READ_ERRORS, MetadataError, parse_vdf, read_metadata, scalar
from .models import Diagnostic, DiscoveryResult, Installation
from .paths import directory_entries, validated_local_root
from .covers import steam_covers

# FullyInstalled can coexist with active/incomplete updates. Never import such
# a snapshot just because bit 4 is set. Running (64) alone is not an update.
_UNSTABLE = 1 | 2 | 8 | 16 | 32 | 128 | 256 | 512 | 1024 | 2048 | 65536 | 131072 | 262144 | 524288 | 1048576 | 2097152 | 4194304 | 8388608


class SteamProvider:
    store = 'steam'

    def __init__(self, roots=()):
        self.roots = tuple(roots)

    def discover(self, sources):
        diagnostics, installs, roots = [], [], {}
        for value in self.roots:
            roots[str(value).casefold()] = Path(value)
        if not self.roots:
            for hive, name in [('HKCU', 'SteamPath'), ('HKLM', 'InstallPath')]:
                for view in (64, 32):
                    try:
                        values = sources.registry.read(hive, view, r'Software\Valve\Steam', (name,))
                        if name in values:
                            value = scalar(values[name])
                            roots[value.casefold()] = Path(value)
                    except READ_ERRORS:
                        diagnostics.append(Diagnostic(self.store, 'registry_unavailable'))
        libraries, clients = {}, []
        for value in roots.values():
            try:
                root = validated_local_root(value)
                clients.append(root)
                libraries[str(root).casefold()] = (root, ())
            except READ_ERRORS:
                diagnostics.append(Diagnostic(self.store, 'invalid_library_root'))
                continue
            try:
                raw, evidence = read_metadata(root, 'steamapps/libraryfolders.vdf', 'steam_library_index', limit=MAX_METADATA_BYTES)
                parsed = parse_vdf(raw)
                if set(parsed) != {'libraryfolders'} or not isinstance(parsed['libraryfolders'], dict):
                    raise MetadataError('invalid_index')
                for key, entry in parsed['libraryfolders'].items():
                    if not key.isascii() or not key.isdecimal():
                        continue
                    try:
                        value = entry.get('path') if isinstance(entry, dict) else entry
                        library = validated_local_root(scalar(value))
                        libraries[str(library).casefold()] = (library, (evidence,))
                    except READ_ERRORS:
                        diagnostics.append(Diagnostic(self.store, 'invalid_library_root'))
            except READ_ERRORS:
                # The primary Steam directory remains useful if its index is
                # absent, changing or malformed. No guessed disk-wide roots.
                diagnostics.append(Diagnostic(self.store, 'library_index_unavailable'))
        for library, evidence in libraries.values():
            try:
                app_root = library / 'steamapps'
                entries = directory_entries(app_root)
            except READ_ERRORS:
                diagnostics.append(Diagnostic(self.store, 'library_unavailable'))
                continue
            for filename, directory in entries:
                if directory or not re.fullmatch(r'appmanifest.*\.acf', filename, re.I):
                    continue
                try:
                    raw, manifest = read_metadata(app_root, filename, 'steam_app_manifest')
                    parsed = parse_vdf(raw)
                    if set(parsed) != {'appstate'} or not isinstance(parsed['appstate'], dict):
                        raise MetadataError('invalid_appstate')
                    state = parsed['appstate']
                    appid = scalar(state.get('appid'), maximum=20)
                    if (not appid.isascii() or not appid.isdecimal()
                            or not 0 < int(appid) <= 0xffffffff or str(int(appid)) != appid
                            or filename.casefold() != f'appmanifest_{appid}.acf'):
                        raise MetadataError('invalid_identity')
                    name = scalar(state.get('name'), maximum=500)
                    flags = scalar(state.get('stateflags'), maximum=10)
                    if not flags.isascii() or not flags.isdecimal() or int(flags) > 0xffffffff:
                        raise MetadataError('invalid_flags')
                    flags = int(flags)
                    pending = False
                    for expected, done in [('bytestodownload', 'bytesdownloaded'), ('bytestostage', 'bytesstaged')]:
                        want, received = state.get(expected, '0'), state.get(done, '0')
                        if (not isinstance(want, str) or not isinstance(received, str)
                                or not want.isascii() or not received.isascii()
                                or not want.isdecimal() or not received.isdecimal()
                                or len(want) > 20 or len(received) > 20):
                            raise MetadataError('invalid_transfer')
                        pending |= int(want) > int(received)
                    if not flags & 4 or flags & _UNSTABLE or pending:
                        diagnostics.append(Diagnostic(self.store, 'installation_incomplete'))
                        continue
                    declared_kind = str(state.get('apptype', '')).casefold()
                    if appid == '228980':
                        diagnostics.append(Diagnostic(self.store, 'ignored_runtime'))
                        continue
                    if declared_kind in {'tool', 'application', 'software', 'dlc', 'music', 'config', 'client'}:
                        category = 'software' if declared_kind in {'tool', 'application', 'software'} else declared_kind
                        diagnostics.append(Diagnostic(self.store, 'ignored_' + category))
                        continue
                    # ACF normally has no application type. Do not guess from
                    # a title or label software as a verified game.
                    kind = 'game' if declared_kind in {'game', 'demo'} else 'unknown'
                    install_dir = scalar(state.get('installdir'))
                    if '/' in install_dir or '\\' in install_dir or install_dir in {'.', '..'}:
                        raise MetadataError('invalid_install_directory')
                    root = validated_local_root(app_root / 'common' / install_dir)
                    installs.append(Installation(self.store, appid, name, root, (*evidence, manifest), kind,
                                                 steam_covers(clients, appid)))
                except READ_ERRORS:
                    diagnostics.append(Diagnostic(self.store, 'manifest_invalid_or_missing_root'))
        if not roots:
            diagnostics.append(Diagnostic(self.store, 'store_not_found'))
        return DiscoveryResult(tuple(installs), tuple(diagnostics))
