"""GOG game registry and bounded optional goggame metadata (both views/hives)."""
import hashlib
import json
import re

from .metadata import READ_ERRORS, MetadataError, parse_json, read_metadata, scalar
from .models import Diagnostic, DiscoveryResult, Installation, ManifestEvidence
from .paths import GameLibraryPathError, validated_local_root
from .covers import gog_covers

_GAMES = r'SOFTWARE\GOG.com\Games'
_UNINSTALL = r'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall'


class GogProvider:
    store = 'gog'

    def discover(self, sources):
        installs, diagnostics, candidates = [], [], []
        for hive in ('HKLM', 'HKCU'):
            for view in (64, 32):
                for key, direct in [(_GAMES, True), (_UNINSTALL, False)]:
                    try:
                        children = sources.registry.children(hive, view, key)
                        if len(children) > 10000:
                            raise MetadataError('registry_limit')
                    except READ_ERRORS:
                        diagnostics.append(Diagnostic(self.store, 'registry_unavailable'))
                        continue
                    for child in children:
                        match = re.fullmatch(r'(\d+)' if direct else r'(\d+)_is1', child)
                        if not match:
                            continue
                        try:
                            names = ('gameName', 'path', 'gameID') if direct else ('Publisher', 'DisplayName', 'InstallLocation')
                            fields = sources.registry.read(hive, view, key + '\\' + child, names)
                            if not direct and fields.get('Publisher') != 'GOG.com':
                                continue
                            appid = match[1]
                            if (len(appid) > 20 or not appid.isascii()
                                    or not 0 < int(appid) <= 0xffffffffffffffff or str(int(appid)) != appid):
                                raise MetadataError('invalid_identity')
                            if direct and fields.get('gameID', appid) != appid:
                                raise MetadataError('invalid_identity')
                            name = scalar(fields.get('gameName' if direct else 'DisplayName'), maximum=500)
                            location = scalar(fields.get('path' if direct else 'InstallLocation'))
                            evidence_raw = json.dumps({'id': appid, 'name': name, 'path': location}, sort_keys=True, ensure_ascii=False).encode('utf-8')
                            evidence = ManifestEvidence(f'gog_registry_{hive.lower()}_{view}', hashlib.sha256(evidence_raw).hexdigest(), len(evidence_raw))
                            candidates.append((appid, name, location, evidence))
                        except READ_ERRORS:
                            diagnostics.append(Diagnostic(self.store, 'invalid_registry_entry'))
        for appid, name, location, evidence in candidates:
            try:
                root = validated_local_root(location)
                additional = ()
                try:
                    raw, info_evidence = read_metadata(root, f'goggame-{appid}.info', 'gog_game_info')
                except GameLibraryPathError as exc:
                    # It is optional for older/offline installers. No reading
                    # arbitrary game files to guess a replacement manifest.
                    if exc.code != 'missing_path':
                        raise
                    info = None
                else:
                    info = parse_json(raw)
                    if not isinstance(info, dict):
                        raise MetadataError('invalid_gog_info')
                    additional = (info_evidence,)
                if info is not None:
                    if str(info.get('gameId', appid)) != appid:
                        raise MetadataError('conflicting_identity')
                    if info.get('rootGameId') and str(info['rootGameId']) != appid:
                        diagnostics.append(Diagnostic(self.store, 'ignored_dlc'))
                        continue
                    if 'playTasks' in info:
                        if not isinstance(info['playTasks'], list):
                            raise MetadataError('invalid_gog_info')
                        if not info['playTasks']:
                            diagnostics.append(Diagnostic(self.store, 'ignored_dlc'))
                            continue
                installs.append(Installation(self.store, appid, name, root, (evidence, *additional),
                                             covers=gog_covers(sources, appid)))
            except READ_ERRORS:
                diagnostics.append(Diagnostic(self.store, 'manifest_invalid_or_missing_root'))
        return DiscoveryResult(tuple(installs), tuple(diagnostics))
