"""Independent Epic .item discovery; an empty launcher index is not authority."""
from pathlib import Path
from dataclasses import replace
import re

from .metadata import MAX_METADATA_BYTES, READ_ERRORS, MetadataError, parse_json, read_metadata, scalar
from .models import Diagnostic, DiscoveryResult, Installation
from .paths import directory_entries, validated_local_root
from .covers import epic_covers


class EpicProvider:
    store = 'epic'

    def __init__(self, program_data=None):
        self.program_data = program_data

    def discover(self, sources):
        diagnostics, installs, catalog_ids = [], [], {}
        value = self.program_data or sources.environ.get('ProgramData') or sources.environ.get('PROGRAMDATA')
        if not value:
            return DiscoveryResult(diagnostics=(Diagnostic(self.store, 'store_not_found'),))
        try:
            base = validated_local_root(value)
        except READ_ERRORS:
            return DiscoveryResult(diagnostics=(Diagnostic(self.store, 'invalid_metadata_root'),))
        indexed = {}
        try:
            raw, _ = read_metadata(base, 'Epic/UnrealEngineLauncher/LauncherInstalled.dat', 'epic_launcher_index', limit=MAX_METADATA_BYTES)
            launcher = parse_json(raw)
            if not isinstance(launcher, dict) or not isinstance(launcher.get('InstallationList'), list):
                raise MetadataError('invalid_index')
            for item in launcher['InstallationList']:
                if isinstance(item, dict) and isinstance(item.get('AppName'), str) and isinstance(item.get('InstallLocation'), str):
                    indexed[item['AppName']] = item['InstallLocation']
        except READ_ERRORS:
            diagnostics.append(Diagnostic(self.store, 'launcher_index_unavailable'))
        folder = Path(base) / 'Epic/EpicGamesLauncher/Data/Manifests'
        try:
            entries = directory_entries(folder)
        except READ_ERRORS:
            return DiscoveryResult(diagnostics=(*diagnostics, Diagnostic(self.store, 'store_not_found')))
        for filename, directory in entries:
            if directory or not filename.casefold().endswith('.item'):
                continue
            try:
                raw, evidence = read_metadata(folder, filename, 'epic_item_manifest', limit=MAX_METADATA_BYTES)
                item = parse_json(raw)
                if not isinstance(item, dict):
                    raise MetadataError('invalid_item')
                appname = scalar(item.get('AppName'), maximum=255)
                if not re.fullmatch(r'[A-Za-z0-9_.-]+', appname):
                    raise MetadataError('invalid_identity')
                name = scalar(item.get('DisplayName'), maximum=500)
                for field in ('bIsIncompleteInstall', 'bNeedsValidation', 'bIsApplication'):
                    if field in item and type(item[field]) is not bool:
                        raise MetadataError('invalid_state')
                if item.get('bIsIncompleteInstall', False) or item.get('bNeedsValidation', False):
                    diagnostics.append(Diagnostic(self.store, 'installation_incomplete'))
                    continue
                categories = item.get('AppCategories', [])
                if not isinstance(categories, list) or any(not isinstance(value, str) for value in categories):
                    raise MetadataError('invalid_categories')
                technical = str(item.get('TechnicalType', '')).casefold()
                parent = item.get('MainGameAppName', '')
                if parent and parent != appname:
                    diagnostics.append(Diagnostic(self.store, 'ignored_dlc'))
                    continue
                if technical in {'dlc', 'addon', 'add-on'} or any(value.casefold() in {'dlc', 'addons'} for value in categories):
                    diagnostics.append(Diagnostic(self.store, 'ignored_dlc'))
                    continue
                if technical in {'editor', 'tool', 'application', 'software'}:
                    diagnostics.append(Diagnostic(self.store, 'ignored_software'))
                    continue
                if appname.casefold() in {'epicgameslauncher', 'epicgamesstore'}:
                    diagnostics.append(Diagnostic(self.store, 'ignored_client'))
                    continue
                root = validated_local_root(scalar(item.get('InstallLocation')))
                if appname in indexed:
                    if str(root).casefold() != str(Path(indexed[appname])).casefold():
                        diagnostics.append(Diagnostic(self.store, 'conflicting_installation'))
                        continue
                kind = 'game' if any(value.casefold() == 'games' for value in categories) else 'unknown'
                # AppName is the launcher's stable application key. Namespace
                # and catalog identifiers are optional public evidence, never
                # launch/authentication commands or ownership tokens.
                installs.append(Installation(self.store, appname, name, root, (evidence,), kind))
                pair = (item.get('CatalogNamespace'), item.get('CatalogItemId'))
                if all(isinstance(value, str) for value in pair):
                    catalog_ids[appname] = pair
            except READ_ERRORS:
                diagnostics.append(Diagnostic(self.store, 'manifest_invalid_or_missing_root'))
        covers = epic_covers(base, catalog_ids.values())
        installs = [replace(item, covers=covers.get(catalog_ids.get(item.store_id), ())) for item in installs]
        return DiscoveryResult(tuple(installs), tuple(diagnostics))
