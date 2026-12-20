"""Synthetic local-store discovery and handle-boundary tests; no real games."""
import dataclasses
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from scriptneko.game_library import EpicProvider, GogProvider, SteamProvider, discover
from scriptneko.game_library.metadata import MetadataError, parse_json, parse_vdf, read_metadata
from scriptneko.game_library.models import Diagnostic, DiscoveryResult, Sources
from scriptneko.game_library import inventory, paths


def quote(value):
    return '"' + str(value).replace('\\', '\\\\').replace('"', '\\"') + '"'


def encode_vdf(values):
    def body(items):
        return '\n'.join(quote(key) + ('\n{\n' + body(value) + '\n}' if isinstance(value, dict) else '\t' + quote(value))
                         for key, value in items.items())
    return body(values).encode('utf-8')


class Registry:
    def __init__(self):
        self.data = {}
        self.calls = []

    def add(self, hive, view, key, values):
        self.data[(hive, view, key.casefold())] = values

    def read(self, hive, view, key, names):
        self.calls.append(('read', hive, view, key, names))
        values = self.data.get((hive, view, key.casefold()), {})
        return {name: values[name] for name in names if name in values}

    def children(self, hive, view, key):
        self.calls.append(('children', hive, view, key))
        prefix = key.casefold() + '\\'
        return tuple(sorted({path[len(prefix):].split('\\')[0] for h, v, path in self.data
                             if h == hive and v == view and path.startswith(prefix)}))


class Fixtures(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='scriptneko-discovery-fixture-')
        self.root = Path(self.temporary.name)
        self.addCleanup(self.temporary.cleanup)
        self.registry = Registry()
        self.sources = Sources(self.registry, {})

    def steam(self, name='Steam', *, index=None):
        root = self.root / name
        (root / 'steamapps/common').mkdir(parents=True)
        if index is not None:
            (root / 'steamapps/libraryfolders.vdf').write_bytes(encode_vdf({'libraryfolders': index}))
        return root

    def app(self, root, appid='101', *, title='Synthetic visual novel', folder=None, flags='4', present=True, **extra):
        folder = folder or f'Game-{appid}'
        state = {'appid': appid, 'name': title, 'installdir': folder, 'StateFlags': flags, **extra}
        path = root / f'steamapps/appmanifest_{appid}.acf'
        path.write_bytes(encode_vdf({'AppState': state}))
        if present:
            (root / 'steamapps/common' / folder).mkdir(parents=True, exist_ok=True)
        return path

    def epic(self, *, index=None):
        base = self.root / 'ProgramData'
        (base / 'Epic/EpicGamesLauncher/Data/Manifests').mkdir(parents=True)
        if index is not None:
            path = base / 'Epic/UnrealEngineLauncher/LauncherInstalled.dat'
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps(index), encoding='utf-8')
        return base

    def epic_item(self, base, appid='SyntheticEpic', **changes):
        root = self.root / ('Epic-' + appid)
        root.mkdir(exist_ok=True)
        item = {'AppName': appid, 'DisplayName': 'Synthetic Epic game', 'InstallLocation': str(root),
                'AppCategories': ['public', 'games', 'applications'], 'bIsIncompleteInstall': False,
                'bNeedsValidation': False, **changes}
        path = base / 'Epic/EpicGamesLauncher/Data/Manifests' / (appid + '.item')
        path.write_text(json.dumps(item), encoding='utf-8')
        return path, root

    def gog(self, appid='1234', *, hive='HKLM', view=32, **changes):
        root = self.root / ('GOG-' + appid)
        root.mkdir(exist_ok=True)
        fields = {'gameID': appid, 'gameName': 'Synthetic GOG game', 'path': str(root), **changes}
        self.registry.add(hive, view, r'SOFTWARE\GOG.com\Games' + '\\' + appid, fields)
        return root

    def link(self, target, link):
        try:
            link.symlink_to(target, target_is_directory=True)
        except OSError:
            if os.name != 'nt':
                raise
            command = subprocess.run(['cmd.exe', '/d', '/c', 'mklink', '/J', str(link), str(target)],
                                     capture_output=True, check=False)
            if command.returncode:
                self.skipTest('Directory links cannot be created on this test host')


class ParserTests(unittest.TestCase):
    def test_complete_keyvalues_parser_supports_comments_escapes_and_both_library_forms(self):
        raw = b'// comment\n"libraryfolders" { "0" "D:\\\\Games" "1" { "path" "E:\\\\Steam" } }'
        parsed = parse_vdf(raw)['libraryfolders']
        self.assertEqual(parsed['0'], 'D:\\Games')
        self.assertEqual(parsed['1']['path'], 'E:\\Steam')
        self.assertEqual(parse_vdf(b'Root { key "a \\"quote\\"" }'), {'root': {'key': 'a "quote"'}})

    def test_vdf_rejects_duplicate_casefold_keys_truncation_extra_braces_and_limits(self):
        for raw in (b'"Root" { "Name" "a" "name" "b" }', b'"Root" {', b'"Root" "unterminated',
                    b'}', b'"Root" { "key" }', b'"Root" "a" }', b'"Root" {\xff}',
                    b'"R" {' * 34 + b'}' * 34, b'"key" "' + b'x' * 4097 + b'"'):
            with self.subTest(raw=raw[:50]), self.assertRaises(MetadataError):
                parse_vdf(raw)

    def test_json_rejects_duplicate_keys_constants_encoding_and_deep_or_huge_data(self):
        for raw in (b'{"x":1,"x":2}', b'{"x":NaN}', b'\xff', b'[' * 35 + b'0' + b']' * 35,
                    b'"' + b'x' * 65537 + b'"', b'x' * (1024 * 1024 + 1)):
            with self.subTest(raw=raw[:40]), self.assertRaises(MetadataError):
                parse_json(raw)


class PathTests(Fixtures):
    def test_readonly_nested_file_and_immutable_identity_from_same_handle(self):
        (self.root / 'nested').mkdir()
        (self.root / 'nested/source.txt').write_bytes(b'synthetic source')
        self.assertEqual(paths.validated_local_root(self.root), self.root)
        with paths.open_readonly(self.root, 'nested/source.txt') as stream:
            identity = paths.file_identity(stream)
            self.assertEqual(stream.read(), b'synthetic source')
            self.assertEqual(identity['size'], 16)
            self.assertEqual(set(identity), {'volume_id', 'file_id', 'size', 'mtime_ns'})
            json.dumps(dict(identity))
            with self.assertRaises(TypeError):
                identity['size'] = 0
            with self.assertRaises(io.UnsupportedOperation):
                stream.write(b'no')
            with self.assertRaises(OSError):
                os.write(stream.fileno(), b'no')
        paths.assert_unchanged(self.root, 'nested/source.txt', identity)

    def test_replacement_and_modified_sources_are_detected(self):
        path = self.root / 'source'
        path.write_bytes(b'first')
        with paths.open_readonly(self.root, 'source') as stream:
            identity = paths.file_identity(stream)
        path.rename(self.root / 'old')
        path.write_bytes(b'first')
        with self.assertRaises(paths.GameLibraryPathError) as caught:
            paths.assert_unchanged(self.root, 'source', identity)
        self.assertEqual(caught.exception.code, 'source_changed')
        with paths.open_readonly(self.root, 'source') as stream:
            identity = paths.file_identity(stream)
        path.write_bytes(b'longer changed')
        with self.assertRaises(paths.GameLibraryPathError):
            paths.assert_unchanged(self.root, 'source', identity)

    def test_unsafe_relative_paths_unc_device_roots_and_parent_segments_are_rejected(self):
        for relative in ('', '../source', '/source', 'a//b', './a', 'a/../b', 'a\\b', 'a:b', 'NUL', 'x. ', 'x\x00'):
            with self.subTest(relative=relative), self.assertRaises(paths.GameLibraryPathError):
                with paths.open_readonly(self.root, relative):
                    self.fail('Unsafe relative path opened')
        roots = [Path('relative'), self.root / '..' / self.root.name, Path(self.root.anchor)]
        if os.name == 'nt':
            roots.extend([r'\\server\share', r'\\?\C:\Windows', r'C:relative'])
        for root in roots:
            with self.subTest(root=str(root)), self.assertRaises(paths.GameLibraryPathError):
                paths.validated_local_root(root)

    def test_directory_links_are_rejected_at_roots_ancestors_files_and_inventory(self):
        target = self.root / 'target'
        target.mkdir()
        (target / 'source').write_bytes(b'never follow')
        alias = self.root / 'alias'
        self.link(target, alias)
        for root in (alias, alias / 'nested'):
            with self.assertRaises(paths.GameLibraryPathError):
                paths.validated_local_root(root)
        with self.assertRaises(paths.GameLibraryPathError):
            with paths.open_readonly(self.root, 'alias/source'):
                self.fail('Linked directory opened')
        with self.assertRaises(paths.GameLibraryPathError):
            paths.list_relative_files(self.root)
        with self.assertRaises(paths.GameLibraryPathError):
            inventory.list_relative_files(self.root)

    def test_pinned_parent_cannot_be_redirected_during_child_open(self):
        nested = self.root / 'nested'
        nested.mkdir()
        (nested / 'source').write_bytes(b'anchored original')
        outside = self.root / 'outside'
        outside.mkdir()
        (outside / 'source').write_bytes(b'untrusted replacement')
        original = paths._child
        swapped = False

        def replace_after_directory_open(parent, name, directory, *, prevent_changes=False):
            nonlocal swapped
            handle = original(parent, name, directory, prevent_changes=prevent_changes)
            if name == 'nested' and directory and not swapped:
                swapped = True
                nested.rename(self.root / 'previous')
                self.link(outside, nested)
            return handle
        with patch.object(paths, '_child', side_effect=replace_after_directory_open):
            with paths.open_readonly(self.root, 'nested/source') as stream:
                self.assertEqual(stream.read(), b'anchored original')
        self.assertTrue(swapped)

    def test_inventory_reads_no_content_and_handles_multiple_native_directory_batches(self):
        nested = self.root / 'nested'
        nested.mkdir()
        for number in range(400):
            (nested / (f'{number:04d}-' + 'x' * 180 + '.exe')).write_bytes(b'MZ synthetic only')
        with patch.object(paths.os, 'fdopen', side_effect=AssertionError('Inventory must not read file contents')):
            entries = paths.list_relative_files(self.root)
            self.assertEqual(inventory.list_relative_files(self.root), entries)
        self.assertEqual(len(entries), 400)
        self.assertEqual(entries, tuple(sorted(entries)))
        with self.assertRaises(paths.GameLibraryPathError) as caught:
            paths.list_relative_files(self.root, max_files=399)
        self.assertEqual(caught.exception.code, 'file_count_limit')
        with self.assertRaises(paths.GameLibraryPathError) as caught:
            inventory.list_relative_files(self.root, max_files=399)
        self.assertEqual(caught.exception.code, 'file_count_limit')
        with self.assertRaises(paths.GameLibraryPathError):
            paths.list_relative_files(self.root, max_depth=0)
        with self.assertRaises(paths.GameLibraryPathError):
            inventory.list_relative_files(self.root, max_depth=0)

    @unittest.skipUnless(os.name == 'nt', 'Requires Windows file sharing semantics')
    def test_inventory_lists_exclusively_held_file_without_reading_its_contents(self):
        import ctypes

        held = self.root / 'unrelated.log'
        held.write_bytes(b'private log')
        (self.root / 'source.dat').write_bytes(b'selected source')
        win = paths._win()
        # OPEN_EXISTING with zero sharing denies a second data reader.
        handle = win.kernel.CreateFileW(str(held), win.READ, 0, None, 3, 0, None)
        if handle == ctypes.c_void_p(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            self.assertEqual(inventory.list_relative_files(self.root), ('source.dat', 'unrelated.log'))
            with self.assertRaises(paths.GameLibraryPathError) as caught:
                with paths.open_readonly(self.root, held.name):
                    self.fail('Exclusive contents were opened for reading')
            self.assertEqual(caught.exception.code, 'path_unavailable')
            with paths.open_readonly(self.root, 'source.dat') as stream:
                self.assertEqual(stream.read(), b'selected source')
        finally:
            win.close(handle)
        with paths.open_readonly(self.root, held.name) as stream:
            self.assertEqual(stream.read(), b'private log')

    def test_inventory_cancel_and_metadata_size_limits_are_not_suppressed(self):
        (self.root / 'metadata.json').write_bytes(b'x' * 32)
        with self.assertRaises(MetadataError):
            read_metadata(self.root, 'metadata.json', 'fixture', limit=16)
        def cancelled():
            raise InterruptedError('fixture cancellation')
        with self.assertRaises(InterruptedError):
            paths.list_relative_files(self.root, check=cancelled)
        with self.assertRaises(InterruptedError):
            inventory.list_relative_files(self.root, check=cancelled)

    def test_inventory_rejects_unicode_or_case_aliases(self):
        (self.root / '\u00e9.txt').write_bytes(b'a')
        (self.root / 'e\u0301.txt').write_bytes(b'b')
        with self.assertRaises(paths.GameLibraryPathError) as caught:
            paths.list_relative_files(self.root)
        self.assertEqual(caught.exception.code, 'duplicate_path')
        with self.assertRaises(paths.GameLibraryPathError) as caught:
            inventory.list_relative_files(self.root)
        self.assertEqual(caught.exception.code, 'duplicate_path')


class SteamTests(Fixtures):
    def test_store_ids_are_canonical_positive_uint32(self):
        root = self.steam()
        for appid in ('0', '001', '4294967296', '101'):
            self.app(root, appid)
        result = SteamProvider([root]).discover(self.sources)
        self.assertEqual([item.store_id for item in result.installations], ['101'])

    def test_registry_both_views_multiple_libraries_and_unindexed_manifest(self):
        primary = self.steam('Primary')
        second = self.steam('Secondary')
        self.app(primary, '101')
        self.app(second, '102', title='Other synthetic game')
        (primary / 'steamapps/libraryfolders.vdf').write_bytes(encode_vdf({'libraryfolders': {
            '0': {'path': str(primary), 'apps': {}}, '1': str(second)}}))
        for hive, view, name in [('HKCU', 64, 'SteamPath'), ('HKLM', 32, 'InstallPath')]:
            self.registry.add(hive, view, r'Software\Valve\Steam', {name: str(primary)})
        result = discover(providers=[SteamProvider()], registry=self.registry, environ={})
        self.assertEqual({item.store_id for item in result.installations}, {'101', '102'})
        self.assertTrue(all(item.manifest_evidence for item in result.installations))
        self.assertTrue(all(item.kind == 'unknown' for item in result.installations))

    def test_installed_flag_is_a_mask_and_pending_update_states_are_excluded(self):
        root = self.steam()
        self.app(root, '101', flags=str(4 | 64))
        self.app(root, '102', flags=str(4 | 1048576))
        self.app(root, '103', flags=str(4 | 2))
        self.app(root, '104', flags='4', BytesToDownload='20', BytesDownloaded='10')
        self.app(root, '105', flags='0')
        self.app(root, '106', flags='4', BytesToStage='20', BytesStaged='19')
        result = SteamProvider([root]).discover(self.sources)
        self.assertEqual([item.store_id for item in result.installations], ['101'])
        self.assertEqual(sum(item.code == 'installation_incomplete' for item in result.diagnostics), 5)

    def test_invalid_manifest_stale_root_and_runtime_do_not_hide_other_games(self):
        root = self.steam()
        self.app(root, '101')
        self.app(root, '102', present=False)
        self.app(root, '103', apptype='software')
        self.app(root, '228980', title='Steamworks Common Redistributables')
        (root / 'steamapps/appmanifest_bad.acf').write_bytes(b'"AppState" {')
        mismatched = self.app(root, '104')
        mismatched.rename(root / 'steamapps/appmanifest_999.acf')
        result = SteamProvider([root]).discover(self.sources)
        self.assertEqual([item.store_id for item in result.installations], ['101'])
        self.assertIn('ignored_runtime', {d.code for d in result.diagnostics})
        self.assertIn('ignored_software', {d.code for d in result.diagnostics})
        self.assertNotIn(str(self.root), repr(result.diagnostics))

    def test_invalid_library_entry_does_not_hide_later_valid_library(self):
        root = self.steam()
        second = self.steam('Other')
        self.app(second)
        (root / 'steamapps/libraryfolders.vdf').write_bytes(encode_vdf({'libraryfolders': {
            '0': str(self.root / 'missing'), '1': {'path': str(second)}}}))
        result = SteamProvider([root]).discover(self.sources)
        self.assertEqual(len(result.installations), 1)

    def test_manifest_cannot_escape_common_directory_or_publish_account_fields(self):
        root = self.steam()
        self.app(root, '101', present=False, folder='../../outside', LastOwner='sensitive-fixture-marker')
        self.app(root, '102', LastOwner='sensitive-fixture-marker')
        result = SteamProvider([root]).discover(self.sources)
        self.assertEqual([item.store_id for item in result.installations], ['102'])
        self.assertNotIn('sensitive-fixture-marker', repr(result))


class EpicTests(Fixtures):
    def test_filesystem_root_and_overlong_title_are_not_installations(self):
        base = self.epic()
        self.epic_item(base, 'DriveRoot', InstallLocation=self.root.anchor)
        self.epic_item(base, 'LongTitle', DisplayName='x' * 501)
        result = EpicProvider(base).discover(self.sources)
        self.assertEqual(result.installations, ())

    def test_items_are_discovered_with_empty_missing_and_malformed_launcher_index(self):
        for index in ({'InstallationList': []}, None, {'wrong': []}):
            with self.subTest(index=index):
                base = self.epic(index=index)
                self.epic_item(base)
                result = EpicProvider(base).discover(self.sources)
                self.assertEqual(len(result.installations), 1)
                import shutil
                shutil.rmtree(base)

    def test_incomplete_invalid_dlc_and_editor_items_do_not_hide_valid_item(self):
        base = self.epic(index={'InstallationList': []})
        self.epic_item(base, 'Ready')
        self.epic_item(base, 'Pending', bIsIncompleteInstall=True)
        self.epic_item(base, 'Validation', bNeedsValidation=True)
        self.epic_item(base, 'DLC', MainGameAppName='Ready')
        self.epic_item(base, 'Editor', TechnicalType='Editor')
        self.epic_item(base, 'BadBoolean', bIsIncompleteInstall='false')
        path, _ = self.epic_item(base, 'Broken')
        path.write_text('{"AppName":"x","AppName":"y"}', encoding='utf-8')
        result = EpicProvider(base).discover(self.sources)
        self.assertEqual([item.store_id for item in result.installations], ['Ready'])
        self.assertIn('installation_incomplete', {d.code for d in result.diagnostics})
        self.assertIn('ignored_dlc', {d.code for d in result.diagnostics})

    def test_conflicting_launcher_location_and_missing_root_are_excluded(self):
        base = self.epic(index={'InstallationList': [{'AppName': 'Conflict', 'InstallLocation': str(self.root / 'Other')}]})
        self.epic_item(base, 'Conflict')
        self.epic_item(base, 'Missing', InstallLocation=str(self.root / 'does-not-exist'))
        result = EpicProvider(base).discover(self.sources)
        self.assertEqual(result.installations, ())
        self.assertIn('conflicting_installation', {d.code for d in result.diagnostics})

    def test_ownership_and_launch_fields_are_never_projected(self):
        base = self.epic()
        self.epic_item(base, OwnershipToken='private-marker', LaunchCommand='private-marker', InstallSessionId='private-marker')
        result = EpicProvider(base).discover(self.sources)
        self.assertEqual(len(result.installations), 1)
        self.assertNotIn('private-marker', repr(result))


class GogTests(Fixtures):
    def test_both_hives_views_uninstall_fallback_and_duplicate_roots(self):
        root = self.gog('100', hive='HKCU', view=64)
        self.gog('101', hive='HKLM', view=32)
        self.registry.add('HKLM', 64, r'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\100_is1',
                          {'Publisher': 'GOG.com', 'DisplayName': 'Synthetic GOG game', 'InstallLocation': str(root)})
        self.registry.add('HKCU', 32, r'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\999_is1',
                          {'Publisher': 'Other publisher', 'DisplayName': 'Not a GOG game', 'InstallLocation': str(root)})
        self.registry.add('HKLM', 64, r'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\{CLIENT}_is1',
                          {'Publisher': 'GOG.com', 'DisplayName': 'GOG GALAXY', 'InstallLocation': str(root)})
        result = discover(providers=[GogProvider()], registry=self.registry, environ={})
        self.assertEqual({item.store_id for item in result.installations}, {'100', '101'})
        self.assertIn('duplicate_installation', {d.code for d in result.diagnostics})
        self.assertEqual({(c[1], c[2]) for c in self.registry.calls}, {('HKLM', 32), ('HKLM', 64), ('HKCU', 32), ('HKCU', 64)})

    def test_optional_info_filters_dlc_and_rejects_corruption_but_is_not_required(self):
        for appid, info in [('100', None), ('101', {'gameId': '101', 'rootGameId': '100'}),
                            ('102', {'gameId': '102', 'playTasks': []}), ('103', '{broken'),
                            ('104', {'gameId': '104', 'playTasks': {}}),
                            ('105', {'gameId': '105', 'rootGameId': '105', 'playTasks': [{'name': 'Play'}]})]:
            root = self.gog(appid)
            if info is not None:
                (root / f'goggame-{appid}.info').write_text(info if isinstance(info, str) else json.dumps(info), encoding='utf-8')
        result = GogProvider().discover(self.sources)
        self.assertEqual({item.store_id for item in result.installations}, {'100', '105'})
        self.assertEqual(sum(d.code == 'ignored_dlc' for d in result.diagnostics), 2)

    def test_identity_mismatch_and_missing_root_are_rejected(self):
        self.gog('100', gameID='999')
        self.gog('101', path=str(self.root / 'missing'))
        result = GogProvider().discover(self.sources)
        self.assertEqual(result.installations, ())

    def test_present_oversize_optional_metadata_is_rejected_instead_of_ignored(self):
        root = self.gog('100')
        (root / 'goggame-100.info').write_bytes(b'x' * (128 * 1024 + 1))
        result = GogProvider().discover(self.sources)
        self.assertEqual(result.installations, ())


class DiscoveryTests(Fixtures):
    def test_only_public_metadata_environment_names_are_passed_to_providers(self):
        seen = []
        class Observer:
            store = 'steam'
            def discover(self, sources):
                seen.append(dict(sources.environ))
                return DiscoveryResult()
        discover(providers=[Observer()], registry=self.registry,
                 environ={'ProgramData': str(self.root), 'API_KEY': 'private-marker', 'HTTP_PROXY': 'private-marker'})
        self.assertEqual(seen, [{'ProgramData': str(self.root)}])

    def test_one_store_failure_does_not_hide_others_and_diagnostics_are_safe(self):
        class Broken:
            store = 'steam'
            def discover(self, sources):
                raise OSError('secret local path and private-data-marker')
        class Empty:
            store = 'gog'
            def discover(self, sources):
                return DiscoveryResult(diagnostics=(Diagnostic('gog', 'store_not_found'),))
        result = discover(providers=[Broken(), Empty()], registry=self.registry, environ={})
        self.assertEqual(len(result.diagnostics), 2)
        self.assertNotIn('private-data-marker', repr(result))

    def test_default_other_platform_is_gracefully_unavailable(self):
        with patch('scriptneko.game_library.os.name', 'posix'):
            result = discover()
        self.assertEqual(result.installations, ())
        self.assertEqual({d.code for d in result.diagnostics}, {'platform_unavailable'})

    def test_results_and_evidence_are_frozen_and_import_services_are_not_dependencies(self):
        root = self.steam()
        self.app(root)
        result = discover(providers=[SteamProvider([root])], registry=self.registry, environ={})
        with self.assertRaises(dataclasses.FrozenInstanceError):
            result.installations[0].root = self.root
        with self.assertRaises(dataclasses.FrozenInstanceError):
            result.installations[0].manifest_evidence[0].sha256 = 'other'


if __name__ == '__main__':
    unittest.main()
