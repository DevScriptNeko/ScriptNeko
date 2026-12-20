# SPDX-License-Identifier: GPL-3.0-only
"""Stock profile pins, synthetic member descriptors and in-memory table edits."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from threading import Event, get_ident
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from plugins.vn_natsume.plugin import BD, CAT, DATA, JA, SET
from plugins.vn_natsume.text import SHAPES
from scriptneko.game_assets import natsume_text_export as export
from scriptneko.game_assets.workspace import _copy
from scriptneko.game_assets.contracts import ArchiveIndex, ArchiveMember, GameAssetError, profile_from_dict


class NatsumeTextExportTests(TestCase):
    @classmethod
    def setUpClass(cls):
        path = Path(__file__).resolve().parents[1] / 'plugins/games/steam-3344960-natsume-yujincho/ja/profiles.json'
        cls.profile = profile_from_dict(json.loads(path.read_bytes())['profiles'][0])
        cls.spec, = cls.profile.sources
        cls.origins = {f.name: {'sha256': f.sha256} for f in cls.spec.files}
        pins = tuple(sorted((f.name, bytes.fromhex(f.sha256)) for f in cls.spec.files))
        tables = tuple(ArchiveMember(f't{i}', f'tables/{name}.table', 16, ('text', JA, name))
                       for i, name in enumerate(sorted(SHAPES)))
        images = tuple(ArchiveMember(f'i{i}', f'bc3/{i}.texture2d', 32, ('img', DATA, i * 32, b'prefix', 12, 0))
                       for i in range(4488))
        cls.index = ArchiveIndex(cls.spec.archive.codec_id, tables + images, pins)
        cls.pending = {'t0': ({'kind': 'dialogue'}, tables[0], cls.spec.rules[0], {})}
        updated = dict(pins) | {JA: sha256(b'bundle:edit').digest(), CAT: sha256(b'new catalog').digest()}
        cls.rebuilt = replace(cls.index, members=(replace(tables[0], size=4), *tables[1:], *images),
                              state=tuple(sorted(updated.items())))

    def qualify(self, *, profile=None, spec=None, pending=None, origins=None):
        return export.text_export(profile or self.profile, spec or self.spec, origins or self.origins,
                                  self.index, pending or self.pending)

    def test_only_exact_profile_config_pins_and_dialogue_qualify(self):
        self.assertIsNone(self.qualify(profile=replace(self.profile, profile_id='other:game')))
        self.assertIsNone(self.qualify(profile=replace(self.profile, version='1.0.1')))
        archive = replace(self.spec.archive, config={'variant': 'other'})
        self.assertIsNone(self.qualify(spec=replace(self.spec, archive=archive)))
        for digest in (None, '0' * 64):
            files = (replace(self.spec.files[0], sha256=digest), *self.spec.files[1:])
            self.assertIsNone(self.qualify(spec=replace(self.spec, files=files)))
        self.assertIsNone(self.qualify(pending=self.pending | {'i0': ({'kind': 'image'},)}))
        with self.assertRaises(GameAssetError):
            self.qualify(pending={'i0': ({'kind': 'dialogue'},)})
        with self.assertRaises(GameAssetError):
            self.qualify(origins=self.origins | {SET: {'sha256': '0' * 64}})

    def verify(self, plan, index):
        source = {name: BytesIO(b'stock') for name in (CAT, JA, SET, DATA)}
        inputs = plan.select(source)
        self.assertEqual(set(inputs), {CAT, JA, SET})
        changed = {'t0': SimpleNamespace(open=lambda mode: BytesIO(b'edit'))}

        def rebuild(edits):
            (member, stream), = edits
            self.assertEqual(member.key, 't0')
            return b'bundle:' + stream.read()

        with patch.object(export, 'Tables') as tables, patch.object(export, 'catalog') as catalog:
            tables.return_value.rebuild.side_effect = rebuild
            catalog.return_value.update.return_value = b'new catalog'
            verified = plan.verify(inputs, index, changed)
            tables.assert_called_once_with(source[JA])
            catalog.assert_called_once_with(source[CAT])
            catalog.return_value.update.assert_called_once_with({JA[len(BD):]: (0, len(b'bundle:edit'))})
            return verified

    def test_only_tables_are_projected_but_every_staged_file_is_pinned(self):
        plan = self.qualify()
        self.assertEqual(plan.index.members, self.index.members[:22])
        verified = self.verify(plan, self.rebuilt)
        self.assertEqual(verified.members, self.rebuilt.members[:22])
        self.assertEqual(set(dict(verified.state)), {JA, CAT, SET})
        for name, digest in self.rebuilt.state:
            plan.verify_file(name, digest.hex())
            with self.subTest(file=name), self.assertRaises(GameAssetError):
                plan.verify_file(name, '0' * 64)

    def test_unexpected_bundle_catalogue_or_preserved_file_bytes_fail_verification(self):
        for name in (JA, CAT, SET, DATA, self.spec.files[0].name):
            state = dict(self.rebuilt.state) | {name: sha256(b'changed').digest()}
            with self.subTest(file=name), self.assertRaises(GameAssetError) as error:
                self.verify(self.qualify(), replace(self.rebuilt, state=tuple(sorted(state.items()))))
            self.assertEqual(error.exception.code, 'export_verify')

    def test_copy_checks_bytes_and_calls_observers_only_on_the_coordinator(self):
        plan = self.qualify()
        plan.expected[DATA] = sha256(b'bytes').digest()
        src = {DATA: BytesIO(b'bytes'), JA: BytesIO(b'ignored')}
        out = {DATA: BytesIO(), JA: BytesIO()}
        main = get_ident()
        reports = []

        def observe(*args):
            self.assertEqual(get_ident(), main)
            if args:
                reports.append(args)

        plan.copy_unchanged(src, out, _copy, observe, observe)
        self.assertEqual(out[DATA].getvalue(), b'bytes')
        self.assertEqual(out[JA].getvalue(), b'')
        self.assertEqual(reports, [(1, 1)])
        src[DATA] = BytesIO(b'other')
        with self.assertRaises(GameAssetError) as error:
            plan.copy_unchanged(src, out, _copy, observe, observe)
        self.assertEqual(error.exception.code, 'export_verify')

    def test_cancellation_drains_workers_before_streams_can_close(self):
        entered, drained = Event(), Event()

        def copy(src, dest, *, cancel):
            entered.set()
            try:
                for _ in range(500):
                    if cancel():
                        return
                    drained.wait(.005)
                raise AssertionError('Worker missed cancellation')
            finally:
                drained.set()

        def cancel_after_start():
            if entered.is_set():
                raise GameAssetError('cancelled', 'Cancelled by test')

        with self.assertRaises(GameAssetError) as error:
            self.qualify().copy_unchanged({DATA: BytesIO()}, {DATA: BytesIO()}, copy,
                                          cancel_after_start, lambda *_: None)
        self.assertEqual(error.exception.code, 'cancelled')
        self.assertTrue(drained.is_set())

    def test_texture_descriptors_and_unchanged_member_sizes_are_verified(self):
        image = self.rebuilt.members[-1]
        for altered in (replace(image, state=('img', DATA, 1, b'prefix', 12, 0)), replace(image, size=31)):
            rebuilt = replace(self.rebuilt, members=(*self.rebuilt.members[:-1], altered))
            with self.assertRaises(GameAssetError) as error:
                self.verify(self.qualify(), rebuilt)
            self.assertEqual(error.exception.code, 'export_verify')
