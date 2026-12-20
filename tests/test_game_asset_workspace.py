"""Engine-independent native import/export contracts using tiny fixtures."""
from collections import namedtuple
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import tempfile
import threading
import time
from contextvars import ContextVar
import unittest
from unittest.mock import patch

from PIL import Image
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.workspace import create_workspace, export_workspace, inspect_sources, inspect_workspace, load_workspace
from scriptneko.sdk import (ArchiveIndex, ArchiveMember, CodecRef, Document, GameAssetError,
                            GameAssetRule, GameProfile, GameSource, ImageDocument, ImageFrame, NativePackageContext, Unit)


def png(color):
    output = io.BytesIO()
    Image.new("RGBA", (2, 2), color).save(output, format="PNG")
    return output.getvalue()


def archive(entries):
    return json.dumps({name: value.hex() for name, value in entries.items()}, separators=(",", ":")).encode()


class ArchiveCodec:
    codec_id, version, api_version, can_write = "fixture:archive", "1.0.0", 1, True
    def inspect(self, stream, config):
        stream.seek(0)
        entries = json.loads(stream.read())
        members = tuple(ArchiveMember(str(i), name, len(bytes.fromhex(value))) for i, (name, value) in enumerate(entries.items()))
        return ArchiveIndex(self.codec_id, members)
    def read_member(self, source, index, key, output, config):
        source.seek(0)
        entries = json.loads(source.read())
        member = next(m for m in index.members if m.key == key)
        output.write(bytes.fromhex(entries[member.name]))
    def rebuild(self, source, index, replacements, output, config):
        source.seek(0)
        entries = {k: bytes.fromhex(v) for k, v in json.loads(source.read()).items()}
        for member in index.members:
            if member.key in replacements:
                entries[member.name] = replacements[member.key].read()
        output.write(archive(entries))


class TextCodec:
    format_id, version, api_version = "fixture:text", "1.0.0", 1
    def parse(self, raw, config):
        rows = json.loads(raw)
        units = tuple(Unit(str(i), row["text"], speaker=row["speaker"], order=i) for i, row in enumerate(rows))
        return Document(self.format_id, raw, units, rows)
    def render(self, document, translations, config):
        return json.dumps([row | {"text": translations.get(str(i), row["text"])} for i, row in enumerate(document.state)]).encode()


class ImageCodec:
    codec_id, version, api_version, can_write = "fixture:image", "1.0.0", 1, True
    def decode(self, raw, config):
        return ImageDocument(self.codec_id, raw, (ImageFrame("first", raw, 2, 2),))
    def encode(self, document, replacements, config):
        return replacements.get("first", document.raw)


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.native_context = NativePackageContext('en', 'pl')
        self.registry, self.formats = GameAssetRegistry(), FormatRegistry()
        self.registry.register_archive_codec(ArchiveCodec())
        self.registry.register_image_codec(ImageCodec())
        self.formats.register(TextCodec())
        self.native_text = b'[{"speaker":"Setsuna","text":"Hello","command":7}]'
        self.inputs = {"scene.int": archive({"script.cst": self.native_text, "unknown.bin": b"keep me"}),
                       "image.int": archive({"hero.hg3": png("red"), "other.bin": b"untouched"})}
        self.profile = GameProfile("fixture:game", "1.0.0", "Game", "Engine", "Edition", (
            GameSource("scene.int", CodecRef("fixture:archive", "1.0.0"), (
                GameAssetRule("*.cst", "dialogue", CodecRef("fixture:text", "1.0.0")),
                GameAssetRule("*", "passthrough")), sha256(self.inputs["scene.int"]).hexdigest()),
            GameSource("image.int", CodecRef("fixture:archive", "1.0.0"), (
                GameAssetRule("*.hg3", "image", CodecRef("fixture:image", "1.0.0")),
                GameAssetRule("*", "passthrough")), sha256(self.inputs["image.int"]).hexdigest())))

    def streams(self):
        return {name: io.BytesIO(raw) for name, raw in self.inputs.items()}

    def create(self, name="workspace", **kwargs):
        return create_workspace(self.streams(), self.profile, self.root / name, self.registry, self.formats,
                                reserve_bytes=0, **kwargs, context=self.native_context)

    @unittest.skipUnless(os.name == 'nt', 'Windows private library snapshots')
    def test_library_original_link_is_private_still_hashed_and_falls_back_to_copy(self):
        from scriptneko.game_assets.workspace import _stage_original
        source = self.profile.sources[0]
        installed = self.root / 'game.int'
        installed.write_bytes(self.inputs[source.name])
        private = self.root / 'inputs'
        private.mkdir()
        sealed = private / source.name
        sealed.write_bytes(installed.read_bytes())
        linked = self.root / 'linked'
        with sealed.open('rb') as stream:
            digest, size = _stage_original(stream, linked, source, private, None)
        self.assertEqual((digest, size), (source.sha256, installed.stat().st_size))
        self.assertTrue(linked.samefile(sealed))
        self.assertFalse(linked.samefile(installed))
        linked.unlink()
        for filename, root in (('copy', private), ('default', None)):
            output = self.root / filename
            with sealed.open('rb') as stream, patch.object(os, 'link', side_effect=OSError) as link:
                result = _stage_original(stream, output, source, root, None)
                self.assertEqual(link.call_count, int(root is not None))
            self.assertEqual(result, (digest, size))
            self.assertFalse(output.samefile(sealed))
        sealed.write_bytes(b'changed')
        with sealed.open('rb') as stream:
            digest, size = _stage_original(stream, linked, source, private, None)
        self.assertEqual((digest, size), (sha256(b'changed').hexdigest(), 7))
        self.assertNotEqual(digest, source.sha256)
        self.assertEqual(installed.read_bytes(), self.inputs[source.name])

    def test_live_inspection_reuse_requires_exact_scope_and_still_verifies_copied_bytes(self):
        selected = tuple(self.inputs)
        inspection = inspect_sources(self.streams(), self.profile, self.registry, context=self.native_context)
        with patch('scriptneko.game_assets.workspace.inspect_sources', wraps=inspect_sources) as inspect:
            self.create('fresh', selected_sources=selected, _inspection=inspection)
            inspect.assert_not_called()
            self.create('dialogues', selected_sources=selected, _inspection=inspection, import_kinds=['dialogue'])
            self.assertEqual(inspect.call_count, 1)
            raw = self.inputs['image.int']
            self.inputs['image.int'] = raw[:-1] + bytes([raw[-1] ^ 1])
            with self.assertRaises(GameAssetError) as changed:
                self.create('changed', selected_sources=selected, _inspection=inspection)
            self.assertEqual(changed.exception.code, 'source_fingerprint')
            self.assertFalse((self.root / 'changed').exists())
            self.assertEqual(inspect.call_count, 1)

    def test_metadata_inspection_does_not_extract_or_create_workspace(self):
        with patch.object(self.registry, "read_member", side_effect=AssertionError("Extraction during inspection")):
            result = inspect_sources(self.streams(), self.profile, self.registry, context=self.native_context).public()
        self.assertEqual((result["dialogue"], result["image"], result["passthrough"]), (1, 1, 2))
        self.assertTrue(result["native_export_supported"])
        self.assertEqual(list(self.root.iterdir()), [])

    def test_explicit_exclusions_preserve_non_image_movie_and_shadowed_text_on_every_path(self):
        self.inputs = {'mixed.int': archive({'active.cst':self.native_text, 'stale/old.cst':b'opaque old code',
                                             'hero.hg3':png('red'), 'movie.hg3':b'opaque movie'})}
        self.profile = GameProfile('fixture:excluded', '1.0.0', 'Game', 'Engine', 'Edition', (
            GameSource('mixed.int',CodecRef('fixture:archive','1.0.0'),(
                GameAssetRule('*.cst','dialogue',CodecRef('fixture:text','1.0.0'),excludes=('stale/*',)),
                GameAssetRule('*.hg3','image',CodecRef('fixture:image','1.0.0'),excludes=('movie.hg3',)),
                GameAssetRule('stale/old.cst','passthrough'),GameAssetRule('*','passthrough'))),))
        with patch.object(self.registry,'read_member',side_effect=AssertionError('Inspection extracted a member')):
            inspection=inspect_sources(self.streams(),self.profile,self.registry, context=self.native_context).public()
        self.assertEqual((inspection['dialogue'],inspection['image'],inspection['passthrough']),(1,1,2))
        imported=self.create()
        self.assertEqual(len(imported.manifest['assets']),2)
        self.assertEqual(load_workspace(imported.root).manifest,imported.manifest)
        self.assertEqual(inspect_workspace(imported.root,self.registry,self.formats)['assets'],2)
        item=next(a for a in imported.manifest['assets'] if a['kind']=='image')
        exported=export_workspace(imported.root,self.root/'export',self.registry,self.formats,
            image_replacements={item['frames'][0]['image_path']:png('blue')},reserve_bytes=0)
        values={k:bytes.fromhex(v) for k,v in json.loads((exported.root/'mixed.int').read_bytes()).items()}
        self.assertEqual(values['hero.hg3'],png('blue'))
        self.assertEqual(values['movie.hg3'],b'opaque movie')
        self.assertEqual(values['stale/old.cst'],b'opaque old code')
        self.assertEqual(values['active.cst'],self.native_text)
        # A forged cached image must not regain editability through the broad
        # positive pattern when its name is explicitly excluded.
        manifest=json.loads((imported.root/'workspace.json').read_text())
        next(a for a in manifest['assets'] if a['kind']=='image')['member_name']='movie.hg3'
        (imported.root/'workspace.json').write_text(json.dumps(manifest))
        with self.assertRaises(GameAssetError):load_workspace(imported.root)

    def test_exclusions_disambiguate_editable_rules_without_changing_fallback_order(self):
        raw=archive({'active.cst':self.native_text,'special/other.cst':self.native_text})
        def profile(excludes):
            return GameProfile('fixture:split','1.0.0','Game','Engine','Edition',(
                GameSource('source.int',CodecRef('fixture:archive','1.0.0'),(
                    GameAssetRule('*.cst','dialogue',CodecRef('fixture:text','1.0.0'),excludes=excludes),
                    GameAssetRule('special/*.cst','dialogue',CodecRef('fixture:text','1.0.0')),
                    GameAssetRule('*','passthrough'))),))
        result=inspect_sources({'source.int':io.BytesIO(raw)},profile(('special/*',)),self.registry, context=self.native_context).public()
        self.assertEqual(result['dialogue'],2)
        with self.assertRaises(GameAssetError):
            inspect_sources({'source.int':io.BytesIO(raw)},profile(()),self.registry, context=self.native_context)

    def test_import_tracks_immutable_archives_native_documents_and_png_frames(self):
        result = self.create()
        self.assertTrue((result.root / "workspace.json").is_file())
        self.assertEqual(len(result.manifest["assets"]), 2)
        for source in result.manifest["sources"]:
            self.assertEqual((result.root / source["original_path"]).read_bytes(), self.inputs[source["name"]])
        text = next(a for a in result.manifest["assets"] if a["kind"] == "dialogue")
        image = next(a for a in result.manifest["assets"] if a["kind"] == "image")
        self.assertEqual((result.root / text["document_path"]).read_bytes(), self.native_text)
        self.assertEqual((result.root / image["frames"][0]["image_path"]).read_bytes(), png("red"))

    def test_no_edit_export_returns_byte_identical_native_archives(self):
        imported = self.create()
        exported = export_workspace(imported.root, self.root / "export", self.registry, self.formats, reserve_bytes=0)
        for name, raw in self.inputs.items():
            self.assertEqual((exported.root / name).read_bytes(), raw)
        self.assertTrue(all(s["changed_members"] == 0 for s in exported.manifest["sources"]))

    def test_progress_counts_files_and_containers_without_claiming_early_publication(self):
        events = []
        imported = self.create(progress=events.append)
        self.assertEqual([(e['done'], e['total']) for e in events if e['phase'] == 'copy_original'],
                         [(0, 2), (1, 2)])
        events.clear()
        export_workspace(imported.root, self.root / "export", self.registry, self.formats,
                         progress=events.append, reserve_bytes=0)
        for phase in ('verify_original', 'prepare_export'):
            self.assertEqual([(e['done'], e['total']) for e in events if e['phase'] == phase],
                             [(0, 2), (1, 2)])
        self.assertEqual(events[-1]['phase'], 'complete')

    def test_export_preflight_checks_all_baselines_before_creating_output(self):
        imported = self.create()
        self.assertEqual(load_workspace(imported.root).manifest, imported.manifest)
        inspection = inspect_workspace(imported.root, self.registry, self.formats)
        self.assertEqual(inspection["assets"], 2)
        last = imported.root / imported.manifest["sources"][-1]["original_path"]
        last.write_bytes(b"bad")
        with patch("scriptneko.game_assets.workspace.tempfile.mkdtemp", side_effect=AssertionError("Stage created before preflight")):
            with self.assertRaises(GameAssetError):
                export_workspace(imported.root, self.root / "export", self.registry, self.formats, reserve_bytes=0)

    def test_progress_observer_failure_cannot_veto_committed_workspace(self):
        def fail(event):
            raise RuntimeError("broken observer")
        imported = self.create(progress=fail)
        exported = export_workspace(imported.root, self.root / "export", self.registry, self.formats,
                                    progress=fail, reserve_bytes=0)
        self.assertTrue(imported.root.is_dir())
        self.assertTrue(exported.root.is_dir())

    def test_text_and_image_changes_preserve_passthrough_and_commands(self):
        imported = self.create()
        text = next(a for a in imported.manifest["assets"] if a["kind"] == "dialogue")
        image = next(a for a in imported.manifest["assets"] if a["kind"] == "image")
        document = self.formats.parse("fixture:text", self.native_text, {})
        native_edited = self.formats.render(document, {"0": "Cześć"}, {})
        result = export_workspace(imported.root, self.root / "export", self.registry, self.formats,
                                  document_replacements={text["document_path"]: native_edited},
                                  image_replacements={image["frames"][0]["image_path"]: png("blue")}, reserve_bytes=0)
        scene = {k: bytes.fromhex(v) for k, v in json.loads((result.root / "scene.int").read_bytes()).items()}
        images = {k: bytes.fromhex(v) for k, v in json.loads((result.root / "image.int").read_bytes()).items()}
        self.assertEqual(json.loads(scene["script.cst"])[0], {"speaker": "Setsuna", "text": "Cześć", "command": 7})
        self.assertEqual(scene["unknown.bin"], b"keep me")
        self.assertEqual(images["other.bin"], b"untouched")
        self.assertEqual(images["hero.hg3"], png("blue"))

    def test_original_mutation_rejects_export_and_cleans_stage(self):
        imported = self.create()
        path = imported.root / imported.manifest["sources"][0]["original_path"]
        path.write_bytes(b"corrupt")
        with self.assertRaisesRegex(GameAssetError, "baseline"):
            export_workspace(imported.root, self.root / "export", self.registry, self.formats, reserve_bytes=0)
        self.assertFalse((self.root / "export").exists())
        self.assertFalse(list(self.root.glob(".game-*")))

    def test_wrong_edition_archive_is_rejected_before_extracting(self):
        sources = self.streams()
        sources["scene.int"] = io.BytesIO(archive({"different.cst": self.native_text}))
        with self.assertRaisesRegex(GameAssetError, "edition"):
            create_workspace(sources, self.profile, self.root / "workspace", self.registry, self.formats, reserve_bytes=0, context=self.native_context)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_disk_admission_fails_without_partial_directories(self):
        DiskUsage = namedtuple("DiskUsage", "total used free")
        with patch("scriptneko.game_assets.workspace.shutil.disk_usage", return_value=DiskUsage(100, 100, 0)):
            with self.assertRaises(GameAssetError) as error:
                self.create()
        self.assertEqual(error.exception.code, "disk_space")
        self.assertEqual(list(self.root.iterdir()), [])

    def test_explicit_source_subset_and_unknown_source_selection(self):
        imported = self.create(selected_sources=("scene.int",))
        self.assertEqual([s["name"] for s in imported.manifest["sources"]], ["scene.int"])
        with self.assertRaises(GameAssetError):
            inspect_sources(self.streams(), self.profile, self.registry, selected_sources=("not.int",), context=self.native_context)

    def test_ambiguous_editable_rules_fail_before_publication(self):
        source = self.profile.sources[0]
        ambiguous = GameProfile("fixture:ambiguous", "1.0.0", "Game", "Engine", "Edition", (
            GameSource(source.name, source.archive, source.rules + (
                GameAssetRule("script.*", "dialogue", CodecRef("fixture:text", "1.0.0")),)),))
        with self.assertRaises(GameAssetError) as error:
            inspect_sources({"scene.int": io.BytesIO(self.inputs["scene.int"])}, ambiguous, self.registry, context=self.native_context)
        self.assertEqual(error.exception.code, "ambiguous_recipe")

    def test_unknown_replacement_unit_identity_and_missing_codec_version(self):
        imported = self.create()
        text = next(a for a in imported.manifest["assets"] if a["kind"] == "dialogue")
        for replacements in ({"unknown": b"x"}, {text["document_path"]: b'[{"speaker":"Other","text":"Hello"}]'}):
            with self.assertRaises(GameAssetError):
                export_workspace(imported.root, self.root / "export", self.registry, self.formats,
                                 document_replacements=replacements, reserve_bytes=0)
        self.formats.get("fixture:text").version = "2.0.0"
        with self.assertRaisesRegex(GameAssetError, "version"):
            export_workspace(imported.root, self.root / "export", self.registry, self.formats,
                             document_replacements={text["document_path"]: self.native_text}, reserve_bytes=0)

    def test_codec_corruption_of_unchanged_member_fails_export_verification(self):
        imported = self.create()
        text = next(a for a in imported.manifest["assets"] if a["kind"] == "dialogue")
        codec = self.registry.get_archive_codec("fixture:archive")
        original = codec.rebuild
        def corrupt(source, index, replacements, output, config):
            temporary = io.BytesIO()
            original(source, index, replacements, temporary, config)
            entries = {k: bytes.fromhex(v) for k, v in json.loads(temporary.getvalue()).items()}
            entries["unknown.bin"] = b"destroyed"
            output.write(archive(entries))
        codec.rebuild = corrupt
        with self.assertRaisesRegex(GameAssetError, "verification"):
            export_workspace(imported.root, self.root / "export", self.registry, self.formats,
                             document_replacements={text["document_path"]: self.native_text.replace(b"Hello", b"Bye")}, reserve_bytes=0)
        self.assertFalse((self.root / "export").exists())

    def test_image_encoder_that_discards_requested_pixels_is_rejected(self):
        imported = self.create()
        image = next(a for a in imported.manifest["assets"] if a["kind"] == "image")
        self.registry.get_image_codec("fixture:image").encode = lambda document, replacements, config: document.raw
        with self.assertRaisesRegex(GameAssetError, "pixels"):
            export_workspace(imported.root, self.root / "export", self.registry, self.formats,
                             image_replacements={image["frames"][0]["image_path"]: png("blue")}, reserve_bytes=0)

    def test_empty_witness_cannot_hide_a_nonempty_or_unknown_unit(self):
        imported = self.create()
        document = next(asset for asset in imported.manifest['assets'] if asset['kind'] == 'dialogue')['document_path']
        replacement = b'[{"speaker":"Setsuna","text":"Still present","command":7}]'
        for index, witness in enumerate(({document: ['missing']}, {document: ['0', '0']},
                                          {document: ['0']}, {'missing.cst': ['0']}, {document: '0'})):
            with self.subTest(witness=witness), self.assertRaises(GameAssetError) as error:
                export_workspace(imported.root, self.root / ('invalid-empty-' + str(index)), self.registry, self.formats,
                                 document_replacements={document: replacement}, empty_unit_keys=witness, reserve_bytes=0)
            self.assertEqual(error.exception.code, 'document_identity')
        # Declaring one empty unit never authorizes deleting another unit.
        baseline = b'[{"speaker":"Setsuna","text":"First","command":7},{"speaker":"Karen","text":"Second","command":8}]'
        second = dict(self.inputs) | {'scene.int': archive({'script.cst': baseline})}
        profile = GameProfile('fixture:empty-pair', '1.0.0', 'Pair', 'Engine', 'Edition', (
            GameSource('scene.int', CodecRef('fixture:archive', '1.0.0'), (
                GameAssetRule('*.cst', 'dialogue', CodecRef('fixture:text', '1.0.0')),), sha256(second['scene.int']).hexdigest()),))
        pair = create_workspace({'scene.int': io.BytesIO(second['scene.int'])}, profile, self.root / 'pair',
                                self.registry, self.formats, reserve_bytes=0, context=self.native_context)
        path = pair.manifest['assets'][0]['document_path']
        with self.assertRaises(GameAssetError) as error:
            export_workspace(pair.root, self.root / 'deleted-neighbor', self.registry, self.formats,
                             document_replacements={path: b'[]'}, empty_unit_keys={path: ['0']}, reserve_bytes=0)
        self.assertEqual(error.exception.code, 'document_identity')

    def test_empty_witness_allows_a_retained_empty_unit_with_unchanged_context(self):
        imported = self.create()
        document = next(asset for asset in imported.manifest['assets'] if asset['kind'] == 'dialogue')['document_path']
        replacement = b'[{"speaker":"Setsuna","text":"","command":7}]'
        exported = export_workspace(imported.root, self.root / 'retained-empty', self.registry, self.formats,
                                    document_replacements={document: replacement}, empty_unit_keys={document: ['0']}, reserve_bytes=0)
        rows = json.loads((exported.root / 'scene.int').read_bytes())
        self.assertEqual(bytes.fromhex(rows['script.cst']), replacement)

    def test_no_overwrite_symlink_and_forged_lineage_are_rejected(self):
        imported = self.create()
        with self.assertRaises(GameAssetError):
            self.create()
        manifest = imported.manifest
        manifest["assets"][0]["member_name"] = "../escape"
        (imported.root / "workspace.json").write_text(json.dumps(manifest), encoding="utf-8")
        with self.assertRaises(GameAssetError):
            export_workspace(imported.root, self.root / "export", self.registry, self.formats, reserve_bytes=0)
        if hasattr(Path, "symlink_to"):
            link = self.root / "link"
            try:
                link.symlink_to(imported.root, target_is_directory=True)
            except OSError:
                return
            with self.assertRaises(GameAssetError):
                export_workspace(link, self.root / "export", self.registry, self.formats, reserve_bytes=0)

    def test_cancellation_during_extraction_cleans_all_unpublished_artifacts(self):
        cancelled = [False]
        def progress(event):
            if event["phase"] == "extract":
                cancelled[0] = True
        with self.assertRaises(GameAssetError) as error:
            self.create(cancel=lambda: cancelled[0], progress=progress)
        self.assertEqual(error.exception.code, "cancelled")
        self.assertEqual(list(self.root.iterdir()), [])

    def test_parallel_decode_retains_order_context_and_host_thread_archive_access(self):
        codec = self.registry.get_image_codec('fixture:image')
        codec.parallel_decode = True
        context = ContextVar('native-test-context', default=None)
        token = context.set('actor-7')
        self.addCleanup(context.reset, token)
        lock, barrier = threading.Lock(), threading.Barrier(4)
        active, maximum, calls = 0, 0, []
        original = codec.decode
        def decode(raw, config):
            nonlocal active, maximum
            with lock:
                active += 1
                maximum = max(active, maximum)
                calls.append(context.get())
            try:
                barrier.wait(timeout=5)
                return original(raw, config)
            finally:
                with lock:
                    active -= 1
        codec.decode = decode
        producer = threading.get_ident()
        reader = self.registry.read_member
        def read(*args, **kwargs):
            self.assertEqual(threading.get_ident(), producer)
            return reader(*args, **kwargs)
        names = [f'frame-{i}.hg3' for i in range(8)]
        self.inputs['image.int'] = archive({name: png('red') for name in names})
        source = self.profile.sources[1]
        self.profile = GameProfile('fixture:game', '1.0.0', 'Game', 'Engine', 'Edition', (
            GameSource(source.name, source.archive, source.rules),))
        self.inputs.pop('scene.int')
        with patch.object(self.registry, 'read_member', side_effect=read):
            result = self.create(selected_sources=('image.int',))
        self.assertEqual(maximum, 4)
        self.assertEqual(calls, ['actor-7'] * 8)
        self.assertEqual([asset['member_name'] for asset in result.manifest['assets']], names)
        self.assertTrue(all((result.root / asset['frames'][0]['image_path']).is_file() for asset in result.manifest['assets']))

    def test_completed_workers_make_room_without_reordering_the_manifest(self):
        from dataclasses import replace
        codec = self.registry.get_image_codec('fixture:image')
        codec.parallel_decode = True
        decode = codec.decode
        third = threading.Event()
        entries = {'a.hg3': png('red'), 'b.hg3': png('blue'), 'c.hg3': png('green')}
        self.inputs['image.int'] = archive(entries)
        self.profile = replace(self.profile, sources=tuple(
            replace(source, sha256=sha256(self.inputs[source.name]).hexdigest()) for source in self.profile.sources))

        def slow_first(raw, config):
            if raw == entries['a.hg3']:
                self.assertTrue(third.wait(timeout=5), 'A completed worker should free its slot immediately')
            elif raw == entries['c.hg3']:
                third.set()
            return decode(raw, config)

        events = []
        with patch.object(codec, 'decode', side_effect=slow_first):
            result = self.create(selected_sources=('image.int',), _workers=2, progress=events.append)
        self.assertEqual([a['member_name'] for a in result.manifest['assets']], list(entries))
        self.assertEqual([e['completed'] for e in events if e['phase'] == 'extract'], [1, 2, 3])

    def test_cache_preserves_independent_files_and_expires_at_end_of_import(self):
        from dataclasses import replace
        codec = self.registry.get_image_codec('fixture:image')
        codec.parallel_decode = True
        self.inputs['image.int'] = archive({f'copy-{i}.hg3': png('red') for i in range(12)})
        self.profile = replace(self.profile, sources=tuple(
            replace(source, sha256=sha256(self.inputs[source.name]).hexdigest()) for source in self.profile.sources))
        with patch.object(codec, 'decode', wraps=codec.decode) as decode:
            for name in ('one', 'two'):
                result = self.create(name, selected_sources=('image.int',), _workers=4, _cache_bytes=4096)
                paths = {result.root / a['frames'][0]['image_path'] for a in result.manifest['assets']}
                self.assertEqual(len(paths), 12)
                self.assertTrue(all(path.read_bytes() == png('red') for path in paths))
            self.assertEqual(decode.call_count, 2)
            self.create('tiny', selected_sources=('image.int',), _workers=1, _cache_bytes=1)
            self.assertEqual(decode.call_count, 14)

    def test_cache_budget_keys_and_failed_decode(self):
        from scriptneko.game_assets.workspace import _DecodedFrames
        from scriptneko.adapters import native_graphic_capacity as capacity
        for gib, expected in ((None, 0), (1, 0), (3, 0), (4, 32), (5, 128), (6, 128), (16, 256)):
            with patch.object(capacity, '_available_memory', return_value=gib and gib * 1024**3):
                self.assertEqual(capacity.image_cache_budget(), expected * 1024**2)
        cache = _DecodedFrames(1200)
        first = ('digest', b'first')
        second = ('digest', b'other config')
        calls = []

        def decode():
            calls.append(1)
            return (('frame', png('green'), 2, 2, 'sha256'),)

        with self.assertRaises(RuntimeError):
            cache.get(first, lambda: (_ for _ in ()).throw(RuntimeError('invalid')))
        for key in (first, first, second, first):
            cache.get(key, decode)
        self.assertEqual(len(calls), 3)
        self.assertLessEqual(cache.bytes, cache.limit)
        self.assertFalse(cache.pending)

    def test_live_exact_index_avoids_second_scan_only_on_matching_inputs(self):
        from scriptneko.game_assets import workspace
        selected = tuple(self.inputs)
        inspection = inspect_sources(self.streams(), self.profile, self.registry, context=self.native_context)
        with patch.object(workspace, '_inspect_container', wraps=workspace._inspect_container) as inspect:
            self.create('live', selected_sources=selected, _inspection=inspection)
            inspect.assert_not_called()
            self.create('resumed', selected_sources=selected)
            self.assertEqual(inspect.call_count, 2 * len(self.profile.sources))

    @unittest.skipUnless(os.name == 'nt', 'Windows pinned image directories')
    def test_png_writes_pin_each_source_once_and_release_before_publication(self):
        from dataclasses import replace
        from scriptneko.game_assets import workspace

        self.registry.get_image_codec('fixture:image').parallel_decode = True
        self.inputs = {'one.int': archive({'a.hg3': png('red'), 'b.hg3': png('blue')}),
                       'two.int': archive({'c.hg3': png('green')})}
        self.profile = replace(self.profile, sources=tuple(
            replace(self.profile.sources[1], name=name, sha256=sha256(data).hexdigest())
            for name, data in self.inputs.items()))
        original = Path.open
        written = []

        def verify_lease(path, mode='r', *args, **kwargs):
            if path.suffix == '.png' and mode == 'xb':
                for parent in (path.parent, path.parent.parent):
                    with self.assertRaises(OSError):
                        parent.rename(parent.with_name('moved'))
                written.append(path)
            return original(path, mode, *args, **kwargs)

        with patch.object(Path, 'open', verify_lease), patch.object(
                workspace, 'pinned_child_directories', wraps=workspace.pinned_child_directories) as pin:
            result = self.create(_workers=2)
        self.assertEqual(len(written), 3)
        self.assertEqual(pin.call_count, 2)
        result.root.rename(self.root / 'moved')

    @unittest.skipUnless(os.name == 'nt', 'Windows junctions')
    def test_png_write_rejects_junction_substituted_after_mkdir(self):
        import _winapi

        outside = self.root / 'outside'
        outside.mkdir()
        original = Path.mkdir

        def substitute(path, *args, **kwargs):
            original(path, *args, **kwargs)
            if path.parent.parent.name == 'images' and len(path.name) == 32:
                path.rmdir()
                _winapi.CreateJunction(str(outside), str(path))

        with patch.object(Path, 'mkdir', substitute), self.assertRaises(GameAssetError) as raised:
            self.create(selected_sources=('image.int',))
        self.assertEqual(raised.exception.code, 'path')
        self.assertEqual(list(outside.iterdir()), [])
        self.assertEqual(list(self.root.iterdir()), [outside])

    @unittest.skipUnless(os.name == 'nt', 'Windows directory pin fallback')
    def test_png_write_preserves_full_path_checks_on_unsupported_volume(self):
        from scriptneko.game_assets import workspace

        with patch.object(workspace, 'pinned_child_directories',
                          side_effect=workspace.GameLibraryPathError('remote_path')), patch.object(
                workspace, '_no_links', wraps=workspace._no_links) as checks:
            result = self.create(selected_sources=('image.int',))
        frame = result.manifest['assets'][0]['frames'][0]
        parent = Path(frame['image_path']).parent
        # Both path admission and the check immediately before opening the PNG.
        self.assertEqual(sum(call.args[0].parts[-3:] == parent.parts for call in checks.call_args_list), 2)

    def test_parallel_png_writes_reserve_other_workers_bytes_until_close(self):
        from scriptneko.game_assets import workspace
        from dataclasses import replace
        self.registry.get_image_codec('fixture:image').parallel_decode = True
        image = png('red')
        self.inputs['image.int'] = archive({'a.hg3': image, 'b.hg3': image})
        self.profile = replace(self.profile, sources=tuple(
            replace(s, sha256=sha256(self.inputs[s.name]).hexdigest()) for s in self.profile.sources))
        writing = threading.Barrier(2)
        original = Path.open

        def overlap(path, mode='r', *args, **kwargs):
            if path.suffix == '.png' and mode == 'xb':
                writing.wait(timeout=5)
            return original(path, mode, *args, **kwargs)

        with patch.object(Path, 'open', overlap), patch.object(workspace, '_space', wraps=workspace._space) as space:
            result = self.create(selected_sources=('image.int',), _workers=2)
        self.assertIn(2 * len(image), [call.args[1] for call in space.call_args_list])
        self.assertEqual(len(result.manifest['assets']), 2)

    def test_expanded_pool_uses_eight_opted_in_workers_and_preserves_input_order(self):
        codec = self.registry.get_image_codec('fixture:image')
        codec.parallel_decode = True
        barrier = threading.Barrier(8)
        original = codec.decode
        threads = set()
        def decode(raw, config):
            threads.add(threading.get_ident())
            barrier.wait(timeout=10)
            return original(raw, config)
        codec.decode = decode
        names = [f'frame-{i:02}.hg3' for i in range(16)]
        self.inputs['image.int'] = archive({name: png('red') for name in names})
        from dataclasses import replace
        self.profile = replace(self.profile, sources=tuple(
            replace(source, sha256=sha256(self.inputs[source.name]).hexdigest()) for source in self.profile.sources))
        result = self.create(selected_sources=('image.int',), _workers=8)
        self.assertEqual(len(threads), 8)
        self.assertEqual([a['member_name'] for a in result.manifest['assets']], names)

    def test_non_opted_in_codecs_remain_serial_and_raw_queue_budget_limits_workers(self):
        codec = self.registry.get_image_codec('fixture:image')
        lock = threading.Lock()
        active, maximum = 0, 0
        original = codec.decode
        def decode(raw, config):
            nonlocal active, maximum
            with lock:
                active += 1
                maximum = max(maximum, active)
            try:
                time.sleep(.02)
                return original(raw, config)
            finally:
                with lock:
                    active -= 1
        codec.decode = decode
        native_png = png('red')
        self.inputs['image.int'] = archive({f'frame-{i}.hg3': native_png for i in range(8)})
        source = self.profile.sources[1]
        self.profile = GameProfile('fixture:game', '1.0.0', 'Game', 'Engine', 'Edition', (
            GameSource(source.name, source.archive, source.rules),))
        self.inputs.pop('scene.int')
        self.create('serial', selected_sources=('image.int',), _workers=8)
        self.assertEqual(maximum, 1)
        codec.parallel_decode = True
        maximum = 0
        with patch('scriptneko.game_assets.workspace._DECODE_RAW_BUDGET', len(native_png) * 2):
            self.create('bounded', selected_sources=('image.int',), _workers=8)
        self.assertEqual(maximum, 2)

    def test_parallel_worker_failure_waits_for_running_decoders_before_stage_cleanup(self):
        codec = self.registry.get_image_codec('fixture:image')
        codec.parallel_decode = True
        original = codec.decode
        barrier = threading.Barrier(4)
        slow_done = threading.Event()
        red, blue = png('red'), png('blue')
        def decode(raw, config):
            barrier.wait(timeout=5)
            if raw == red:
                raise GameAssetError('fixture_failure', 'Native decoder refused input')
            time.sleep(.05)
            slow_done.set()
            return original(raw, config)
        codec.decode = decode
        self.inputs['image.int'] = archive({f'frame-{i}.hg3': red if i == 0 else blue for i in range(4)})
        source = self.profile.sources[1]
        self.profile = GameProfile('fixture:game', '1.0.0', 'Game', 'Engine', 'Edition', (
            GameSource(source.name, source.archive, source.rules),))
        self.inputs.pop('scene.int')
        with self.assertRaises(GameAssetError) as error:
            self.create(selected_sources=('image.int',))
        self.assertEqual(error.exception.code, 'fixture_failure')
        self.assertTrue(slow_done.is_set())
        self.assertEqual(list(self.root.iterdir()), [])

    def test_incremental_manifest_bytes_reject_asset_before_writing_its_png(self):
        manifest = self.create().manifest
        limit = len(json.dumps(manifest, ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode('utf-8')) - 1
        png_writes = []
        original = Path.write_bytes
        def write(path, data):
            if path.suffix == '.png':
                png_writes.append(path)
            return original(path, data)
        with patch('scriptneko.game_assets.workspace._MANIFEST_LIMIT', limit), patch.object(Path, 'write_bytes', write):
            with self.assertRaisesRegex(GameAssetError, 'manifest exceeds'):
                self.create('limited')
        self.assertEqual(png_writes, [])
        self.assertEqual([path.name for path in self.root.iterdir()], ['workspace'])

    def test_aggregate_member_and_frame_caps_apply_before_publication_and_restore(self):
        from scriptneko.game_assets.workspace import validate_workspace_manifest
        with patch('scriptneko.game_assets.workspace.MAX_ARCHIVE_MEMBERS', 3):
            with self.assertRaisesRegex(GameAssetError, '100000 members'):
                inspect_sources(self.streams(), self.profile, self.registry, context=self.native_context)
        codec = self.registry.get_image_codec('fixture:image')
        original = codec.decode
        def two_frames(raw, config):
            result = original(raw, config)
            return ImageDocument(result.codec_id, raw, (result.frames[0], ImageFrame('second', raw, 2, 2)))
        codec.decode = two_frames
        with patch('scriptneko.game_assets.workspace._FRAME_LIMIT', 1):
            with self.assertRaisesRegex(GameAssetError, '100000 assets or image frames'):
                self.create('limited')
        self.assertEqual(list(self.root.iterdir()), [])
        result = self.create()
        with patch('scriptneko.game_assets.workspace._FRAME_LIMIT', 1):
            with self.assertRaisesRegex(GameAssetError, '100000 image frames'):
                validate_workspace_manifest(result.manifest)


if __name__ == "__main__":
    unittest.main()
