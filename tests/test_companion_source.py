# SPDX-License-Identifier: GPL-3.0-only
"""Read the actual installer bindings and resources without launching an EXE."""

from io import BytesIO
import json
from pathlib import Path
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from scriptneko.game_patches import (
    bustafellows_runtime_resource, chrono_runtime_resource, clockwork_runtime_resource,
    distant_runtime_resource, game_patch_lmrr_resource, large_texture_shrink_runtime,
    nightshade_shrink_runtime, norco_midblock_runtime, oxenfree_map_stock_resource,
    oxenfree_reflection_resource, package_build, short_resize_runtime_resource,
)
from scriptneko.game_patches.companion_source import COMPANION_ASSETS, SOURCE_PINS, source_matches
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.source_delivery import SOURCE_NAME, evidence
from tools.source_snapshot import OPTIONAL_PATCHERS


ROOT = Path(__file__).resolve().parents[1]
ASSETS = 'docs/licenses/assets.json'
PINNED = (
    bustafellows_runtime_resource, chrono_runtime_resource, clockwork_runtime_resource,
    distant_runtime_resource, game_patch_lmrr_resource, nightshade_shrink_runtime,
    norco_midblock_runtime, short_resize_runtime_resource,
)
OTHER = (large_texture_shrink_runtime, oxenfree_map_stock_resource, oxenfree_reflection_resource)


def receipt(directory):
    return json.loads((directory / 'runtime.json').read_bytes())


class CompanionDependencyTests(unittest.TestCase):
    def test_application_matches_all_reviewed_dependency_pairs_without_optional_installers(self):
        # A standard checkout can catch changed host bytes before a developer
        # adds any of the independently distributed installers.
        import sys

        with patch.object(sys, 'path', [str(ROOT / 'tools'), *sys.path]):
            import patcher_companion_release_check as gate

            def read(name, limit):
                raw = (ROOT / name).read_bytes()
                self.assertLessEqual(len(raw), limit)
                return raw

            hosts = {name: evidence((ROOT / name).read_bytes()) for name in SOURCE_PINS}
            for fingerprint in COMPANION_ASSETS:
                pairs = gate._reviewed_dependencies({gate.COMPANION_PINS: None}, read, fingerprint)
                self.assertEqual(pairs.keys(), hosts.keys())
                for name, ((size, digest), host) in pairs.items():
                    with self.subTest(fingerprint=fingerprint, name=name):
                        actual = hosts[name]
                        self.assertEqual(host, (actual['size'], actual['sha256']), name)
                        embedded = {'size': size, 'sha256': digest}
                        self.assertTrue(source_matches(name, embedded, actual, fingerprint))
                        self.assertFalse(source_matches(name, embedded, dict(actual, size=0), fingerprint))
                        self.assertFalse(source_matches(name, embedded, actual, '0' * 64))


# Standard source packages omit the optional bindings and installers together.
# A partial or damaged copy of the development set must still run these checks.
@unittest.skipUnless(
    any((ROOT / name).is_file() for _, binding, files in OPTIONAL_PATCHERS for name in files | {binding}),
    'Standard package without optional installers',
)
class CompanionSourceTests(unittest.TestCase):
    def test_optional_offline_installers_match_their_embedded_archives(self):
        import sys

        def read(name, limit):
            raw = (ROOT / name).read_bytes()
            self.assertLessEqual(len(raw), limit)
            return raw

        with patch.object(sys, 'path', [str(ROOT / 'tools'), *sys.path]):
            import patcher_companion_release_check as gate
            hashes = {n: None for _, binding, files in OPTIONAL_PATCHERS for n in files | {binding}}
            hashes[gate.COMPANION_PINS] = evidence(read(gate.COMPANION_PINS, 16384))['sha256']
            checks = [gate.check, *(item[1] for item in gate.ADDITIONAL_PATCHERS)]
            self.assertEqual(len(checks), 11)
            verified = {check(hashes, read)['executable'] for check in checks}
            self.assertEqual(verified, {directory + 'ScriptNekoPatcher.exe' for directory, _, _ in OPTIONAL_PATCHERS})

            def wrong_binding(name, limit):
                raw = read(name, limit)
                if name == gate.LMRR_PATCHER_BINDING:
                    binding = json.loads(raw)
                    binding['modified_source_members']['src/scriptneko/game_application/native.py']['size'] += 1
                    return json.dumps(binding).encode()
                return raw
            with self.assertRaisesRegex(ValueError, 'LMRR installer source revision changed'):
                gate.check_lmrr(hashes, wrong_binding)

    def test_all_twelve_real_installers_verify_their_bound_resources(self):
        pinned = set()
        directories = set()
        for module in (*PINNED, *OTHER, package_build):
            with self.subTest(module=module.__name__):
                if module is package_build:
                    executable, actual = module.runtime_resource()
                else:
                    executable, actual, *_ = module.resource(ROOT)
                directory = executable.parent
                directories.add(directory)
                record = receipt(directory)
                self.assertEqual(executable.name, record['executable'])
                self.assertEqual(actual, {k: record[k] for k in ('size', 'sha256')})
                for name, prefix in ((SOURCE_NAME, 'source_bundle'), ('THIRD_PARTY_LICENSES.txt', 'license')):
                    self.assertEqual(evidence((directory / name).read_bytes()),
                                     {k: record[f'{prefix}_{k}'] for k in ('size', 'sha256')})
                if module in PINNED:
                    pinned.add(record['source_fingerprint'])
        self.assertEqual(len(directories), 12)
        self.assertEqual(pinned, set(COMPANION_ASSETS))

    def test_only_exact_pairs_for_the_reviewed_build_are_accepted(self):
        # Both are 1.10.0, but each shipped a different asset inventory.
        first = ROOT / chrono_runtime_resource.COMPANION
        second = ROOT / bustafellows_runtime_resource.COMPANION
        self.assertEqual(receipt(first)['runtime_version'], receipt(second)['runtime_version'])
        fingerprint = receipt(first)['source_fingerprint']
        with ZipFile(first / SOURCE_NAME) as archive, ZipFile(second / SOURCE_NAME) as other:
            for name in SOURCE_PINS:
                frozen = evidence(archive.read(name))
                host = evidence((ROOT / name).read_bytes())
                self.assertTrue(source_matches(name, frozen, host, fingerprint))
                self.assertFalse(source_matches(name, frozen, host, '0' * 64))
                self.assertFalse(source_matches('unrelated', frozen, host, fingerprint))
                self.assertFalse(source_matches(name, host, host, fingerprint))
                self.assertFalse(source_matches(name, frozen, frozen, fingerprint))
                for change in ({'sha256': '0' * 64}, {'size': 0}):
                    self.assertFalse(source_matches(name, dict(frozen, **change), host, fingerprint))
                    self.assertFalse(source_matches(name, frozen, dict(host, **change), fingerprint))
            self.assertFalse(source_matches(ASSETS, evidence(other.read(ASSETS)),
                                            evidence((ROOT / ASSETS).read_bytes()), fingerprint))

    def test_all_eight_reject_host_drift_including_an_ordinary_dependency(self):
        read = Path.read_bytes
        for name in (*SOURCE_PINS, 'LICENSE'):
            def changed(path):
                data = read(path)
                return data[:-1] + bytes([data[-1] ^ 1]) if path == ROOT / name else data

            with patch.object(Path, 'read_bytes', changed):
                for module in PINNED:
                    # The LMRR-specific native implementation is checked
                    # against its own binding, independent of the host copy.
                    if module is game_patch_lmrr_resource and name in module.REPLACED:
                        continue
                    with self.subTest(module=module.__name__, name=name):
                        with self.assertRaisesRegex(PatchError, '^runtime_unavailable$'):
                            module.resource(ROOT)

    def test_receipt_source_and_executable_still_fail_independently_on_tamper(self):
        module = distant_runtime_resource
        original = module.open_readonly
        for target in ('runtime.json', SOURCE_NAME, 'ScriptNekoPatcher.exe'):
            def changed(directory, name, **options):
                if name != target:
                    return original(directory, name, **options)
                data = (directory / name).read_bytes()
                return BytesIO(data[:-1] + bytes([data[-1] ^ 1]))

            with self.subTest(name=target), patch.object(module, 'open_readonly', changed):
                with self.assertRaisesRegex(PatchError, '^runtime_unavailable$'):
                    module.resource(ROOT)
