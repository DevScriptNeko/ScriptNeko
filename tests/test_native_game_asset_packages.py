"""Native game baselines survive full project ZIP transfer without codecs."""
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
import json
import shutil
from unittest import TestCase
from unittest.mock import patch
import zipfile

from scriptneko.game_assets.workspace import export_workspace, load_workspace
from scriptneko.sdk import NativePackageContext
from scriptneko.project_packages import PackageError, PackageLimits
from scriptneko.project_packages import native_game_assets
from scriptneko.project_packages.archive import strict_json, json_bytes
from tests import test_project_packages as package_fixture
from tests import test_game_asset_workspace as workspace_fixture

RECIPE = package_fixture.RECIPE
png = workspace_fixture.png


class NativePackageTests(TestCase):
    def setUp(self):
        self.fixture = package_fixture.ProjectPackagesTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.native = workspace_fixture.WorkspaceTests()
        self.native.setUp()
        self.addCleanup(self.native.doCleanups)
        self.native.native_context = NativePackageContext("ja", "pl")
        self.workspace = self.native.create()
        self.engine = self.fixture.engine
        self.old_import = 'f0' * 16
        self.graphic = 'c' * 32
        self.version = 'd' * 32
        self.blob = 'e' * 32
        dialogue = next(asset for asset in self.workspace.manifest['assets'] if asset['kind'] == 'dialogue')
        image = next(asset for asset in self.workspace.manifest['assets'] if asset['kind'] == 'image')
        self.document_path = dialogue['document_path']
        self.image_path = image['frames'][0]['image_path']
        target = self.fixture.folder / self.document_path
        target.parent.mkdir(parents=True)
        shutil.copyfile(self.workspace.root / self.document_path, target)
        self.publication = {'documents': {self.document_path: self.document_path},
                            'images': {self.image_path: {'graphic_id': self.graphic, 'source_version_id': self.version}}}
        self.source = {'workspace': self.workspace.root, 'publication': self.publication,
                       'manifest_sha256': sha256(json_bytes(self.workspace.manifest)).hexdigest()}
        self.metadata = self.fixture.metadata | {'_game_assets_import': self.old_import, 'allow_graphics': True,
                                                'templates': ['fixture', 'native']}
        self.recipes = {'fixture': RECIPE, 'native': {'schema_version': 2, 'name': 'native', 'description': '',
                         'file_extension': '.cst', 'template_type': 'fixture:text', 'config': {}}}
        connection = self.fixture.conn
        connection.execute('UPDATE projects SET metadata=? WHERE id=?', (json.dumps(self.metadata), self.fixture.project))
        connection.execute('INSERT INTO documents(id,project_id,file_key) VALUES(?,?,?)',
                           ('native-doc', self.fixture.project, self.document_path))
        connection.execute('''INSERT INTO translator_editor_entries(id,document_id,unit_id,source_text,target_text,speaker,unit_order,revision)
            VALUES(13,'native-doc','0','Hello','Witaj','Setsuna',0,1)''')
        raw = png('red')
        connection.execute('INSERT INTO project_graphic_blobs(id,project_id,sha256,mime,size,width,height,content) VALUES(?,?,?,?,?,?,?,?)',
                           (self.blob, self.fixture.project, sha256(raw).hexdigest(), 'image/png', len(raw), 2, 2, raw))
        connection.execute('INSERT INTO project_graphics(id,project_id,name,created_at,updated_at) VALUES(?,?,?,?,?)',
                           (self.graphic, self.fixture.project, 'Native frame', 1, 1))
        connection.execute('''INSERT INTO project_graphic_versions(id,project_id,graphic_id,blob_id,kind,locale,number,filename,
            mime,size,sha256,width,height,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
            (self.version, self.fixture.project, self.graphic, self.blob, 'source', 'ja', 1, 'frame.png',
             'image/png', len(raw), sha256(raw).hexdigest(), 2, 2, 1))
        connection.execute('UPDATE project_graphics SET current_source_version_id=? WHERE id=?', (self.version, self.graphic))
        connection.commit()

    def package(self, name='native.zip', **kwargs):
        self.fixture.conn.execute('BEGIN')
        try:
            result = self.engine.export(self.fixture.conn, self.fixture.project, self.fixture.root / name,
                project_root=self.fixture.folder, recipes=self.recipes, effective_prompt='Generic instructions',
                native_source=self.source, **kwargs)
        finally:
            self.fixture.conn.rollback()
        return self.engine.preview(result.path)

    def test_native_originals_are_streamed_and_source_png_is_not_duplicated(self):
        package = self.package()
        self.assertEqual(package.manifest['version'], 4)
        self.assertEqual(len([item for item in package.files.values() if item['kind'] == 'native']), 2)
        self.assertNotIn('_game_assets_import', package.metadata)
        with zipfile.ZipFile(package.path) as archive:
            envelope = strict_json(archive.read(native_game_assets.DATA_PATH))
            self.assertNotIn(self.old_import, archive.read(native_game_assets.DATA_PATH).decode())
            self.assertEqual(envelope['documents'][self.document_path], 'project/' + self.document_path)
            self.assertFalse(any(name.startswith('images/') or '/images/' in name for name in archive.namelist()))
        self.assertEqual(len(package.sections['project_graphic_blobs']), 1)

    def test_restore_rebinds_native_graphics_and_retains_native_export(self):
        package = self.package()
        destination = self.fixture.destination()
        imported = self.engine.apply(destination, package, project_id='native-clone', folder='NativeClone')
        self.assertNotEqual(imported.native['import_id'], self.old_import)
        self.assertEqual(imported.metadata['_game_assets_import'], imported.native['import_id'])
        rebound = imported.native['publication']['images'][self.image_path]
        self.assertEqual(rebound['graphic_id'], imported.id_maps['project_graphics'][self.graphic])
        self.assertEqual(rebound['source_version_id'], imported.id_maps['project_graphic_versions'][self.version])
        staged = self.engine.stage(package, self.fixture.root / 'native-stage', imported.id_maps, native=imported.native)
        loaded = load_workspace(staged.native / 'workspace')
        self.assertEqual(loaded.manifest, self.workspace.manifest)
        # Archive and image codecs were unavailable while preview/apply/stage
        # ran. Once installed, the restored immutable baseline exports normally.
        exports = export_workspace(loaded.root, self.fixture.root / 'native-delivery', self.native.registry,
                                   self.native.formats, reserve_bytes=0)
        for name, expected in self.native.inputs.items():
            self.assertEqual((exports.root / name).read_bytes(), expected)
        document = self.native.formats.parse('fixture:text', self.native.native_text, {})
        edited = self.native.formats.render(document, {'0': 'Witaj'}, {})
        exports = export_workspace(loaded.root, self.fixture.root / 'edited-delivery', self.native.registry,
                                  self.native.formats, document_replacements={self.document_path: edited}, reserve_bytes=0)
        rebuilt = json.loads((exports.root / 'scene.int').read_bytes())
        self.assertEqual(bytes.fromhex(rebuilt['script.cst']), edited)
        self.assertEqual(bytes.fromhex(rebuilt['unknown.bin']), b'keep me')
        self.assertFalse((loaded.root / self.image_path).exists())

    def test_selected_native_scope_survives_zip_restore_without_losing_other_originals(self):
        self.workspace = self.native.create(name='image-only-workspace', import_kinds=['image'])
        self.source.update(workspace=self.workspace.root, import_kinds=['image'],
                           manifest_sha256=sha256(json_bytes(self.workspace.manifest)).hexdigest(),
                           publication={'documents': {}, 'images': self.publication['images']})
        package = self.package(name='image-only.zip')
        self.assertEqual(package.native_game_assets['import_kinds'], ['image'])
        self.assertEqual({asset['kind'] for asset in package.native_game_assets['workspace']['assets']}, {'image'})
        destination = self.fixture.destination()
        imported = self.engine.apply(destination, package, project_id='image-clone', folder='ImageClone')
        self.assertEqual(imported.native['import_kinds'], ['image'])
        staged = self.engine.stage(package, self.fixture.root / 'image-stage', imported.id_maps, native=imported.native)
        loaded = load_workspace(staged.native / 'workspace')
        result = export_workspace(loaded.root, self.fixture.root / 'image-noop', self.native.registry,
                                  self.native.formats, reserve_bytes=0)
        for name, raw in self.native.inputs.items():
            self.assertEqual((result.root / name).read_bytes(), raw)
        for scope in ([], ['dialogue'], ['image', 'dialogue']):
            with self.subTest(scope=scope):
                invalid = deepcopy(package.native_game_assets)
                invalid['import_kinds'] = scope
                with self.assertRaises(PackageError):
                    native_game_assets.validate(invalid, package.files, package.sections, metadata=package.metadata)

    def test_versioned_patch_descriptors_survive_zip_restore_without_loading_strategies(self):
        configurations = {
            kind: {'patch': {'id': 'fixture:edition', 'version': '1.2.3', 'config': {
                'kind': kind, 'nested': {'flags': [True, False, None], 'label': 'ć—Ąćś¬čŞž / ZaĹĽĂłĹ‚Ä‡',
                                        'options': [{'mode': 'exact', 'value': 3.5}]}}}}
            for kind in ('dialogue', 'image')
        }
        sources = []
        for source in self.native.profile.sources:
            rules = tuple(replace(rule, codec=replace(rule.codec, config=configurations[rule.kind]))
                          if rule.kind in configurations else rule for rule in source.rules)
            sources.append(replace(source, rules=rules))
        self.native.profile = replace(self.native.profile, version='1.1.0', sources=tuple(sources))
        self.workspace = self.native.create(name='workspace-with-patches')
        self.source['workspace'] = self.workspace.root
        self.source['manifest_sha256'] = sha256(json_bytes(self.workspace.manifest)).hexdigest()
        self.recipes['native']['config'] = deepcopy(configurations['dialogue'])
        expected = deepcopy(self.workspace.manifest)

        # This patch identity is deliberately not registered anywhere. ZIP
        # capture/preview/apply/stage retain inert data and never resolve it or
        # invoke native codecs, even when the descriptor contains nested JSON.
        with (patch.object(self.native.registry, 'inspect', side_effect=AssertionError('Archive codec during transfer')),
              patch.object(self.native.registry, 'decode', side_effect=AssertionError('Image codec during transfer')),
              patch.object(self.native.formats, 'parse', side_effect=AssertionError('Scenario codec during transfer'))):
            package = self.package(name='native-patches.zip')
            self.assertEqual(package.native_game_assets['workspace'], expected)
            self.assertEqual(package.recipes['native']['config'], configurations['dialogue'])
            destination = self.fixture.destination()
            imported = self.engine.apply(destination, package, project_id='patched-clone', folder='PatchedClone')
            staged = self.engine.stage(package, self.fixture.root / 'patched-stage',
                                       imported.id_maps, native=imported.native)
            loaded = load_workspace(staged.native / 'workspace')

        self.assertEqual(loaded.manifest, expected)
        self.assertEqual(loaded.manifest['profile']['version'], '1.1.0')
        rules = [rule for source in loaded.manifest['profile']['sources'] for rule in source['rules']
                 if rule['kind'] in configurations]
        self.assertEqual({rule['kind'] for rule in rules}, set(configurations))
        for item in (*rules, *loaded.manifest['assets']):
            with self.subTest(kind=item['kind'], source='rule' if 'pattern' in item else 'asset'):
                self.assertEqual(item['codec']['version'], '1.0.0')
                self.assertEqual(item['codec']['config'], configurations[item['kind']])
                self.assertEqual(item['codec']['config']['patch']['version'], '1.2.3')
        self.assertNotEqual(imported.native['import_id'], self.old_import)

    def test_explicit_exclusions_survive_transfer_and_keep_opaque_native_members(self):
        values={'script.cst':self.native.native_text,'excluded.cst':b'opaque native code','unknown.bin':b'keep me'}
        self.native.inputs['scene.int']=workspace_fixture.archive(values)
        sources=[]
        for source in self.native.profile.sources:
            if source.name=='scene.int':
                rules=tuple(replace(rule,excludes=('excluded.cst',)) if rule.kind=='dialogue' else rule for rule in source.rules)
                source=replace(source,rules=rules,sha256=sha256(self.native.inputs[source.name]).hexdigest())
            sources.append(source)
        self.native.profile=replace(self.native.profile,sources=tuple(sources))
        self.workspace=self.native.create(name='workspace-with-exclusions')
        self.source['workspace']=self.workspace.root
        self.source['manifest_sha256']=sha256(json_bytes(self.workspace.manifest)).hexdigest()
        with (patch.object(self.native.registry,'inspect',side_effect=AssertionError('Codec during transfer')),
              patch.object(self.native.formats,'parse',side_effect=AssertionError('Parser during transfer'))):
            package=self.package(name='native-exclusions.zip')
            imported=self.engine.apply(self.fixture.destination(),package,project_id='excluded-clone',folder='ExcludedClone')
            staged=self.engine.stage(package,self.fixture.root/'excluded-stage',imported.id_maps,native=imported.native)
            loaded=load_workspace(staged.native/'workspace')
        self.assertEqual(loaded.manifest,self.workspace.manifest)
        source=next(item for item in loaded.manifest['profile']['sources'] if item['name']=='scene.int')
        self.assertEqual(source['rules'][0]['excludes'],['excluded.cst'])
        exported=export_workspace(loaded.root,self.fixture.root/'excluded-delivery',self.native.registry,self.native.formats,reserve_bytes=0)
        self.assertEqual((exported.root/'scene.int').read_bytes(),self.native.inputs['scene.int'])

    def test_native_project_without_baseline_fails_instead_of_losing_exportability(self):
        self.fixture.conn.execute('BEGIN')
        try:
            with self.assertRaises(PackageError):
                self.engine.capture(self.fixture.conn, self.fixture.project, self.fixture.root / 'incomplete',
                    project_root=self.fixture.folder, recipes=self.recipes, effective_prompt='Generic instructions')
        finally:
            self.fixture.conn.rollback()

    def test_structural_preview_and_restore_do_not_run_native_codecs(self):
        with patch.object(self.native.registry, 'inspect', side_effect=AssertionError('Codec during package restore')):
            package = self.package()
            destination = self.fixture.destination()
            imported = self.engine.apply(destination, package, project_id='inactive-clone', folder='InactiveClone')
            self.engine.stage(package, self.fixture.root / 'inactive-stage', imported.id_maps, native=imported.native)

    def test_native_source_graph_profile_and_hash_corruption_are_rejected(self):
        package = self.package()
        for mutation in (
            lambda value: value['publication']['images'][self.image_path].update(graphic_id='9' * 32),
            lambda value: value['publication']['images'][self.image_path].update(source_version_id='8' * 32),
            lambda value: value['workspace']['profile']['sources'][0]['archive'].update(version='garbage'),
            lambda value: value['originals'].update({'../escape': 'native/' + 'a' * 64 + '.bin'}),
            lambda value: value['documents'].update({self.document_path: 'project/a.json'}),
        ):
            value = deepcopy(package.native_game_assets)
            mutation(value)
            with self.assertRaises(PackageError):
                native_game_assets.validate(value, package.files, package.sections, metadata=package.metadata)

    def test_unreferenced_native_bytes_and_absent_envelope_are_rejected(self):
        package = self.package()
        with self.assertRaises(PackageError):
            native_game_assets.validate(None, package.files, package.sections, metadata=package.metadata)
        files = deepcopy(package.files)
        files['native/' + '1' * 64 + '.bin'] = {'kind': 'native', 'size': 1, 'sha256': '1' * 64}
        with self.assertRaises(PackageError):
            native_game_assets.validate(package.native_game_assets, files, package.sections, metadata=package.metadata)

    def test_large_source_intake_uses_bounded_stream_reads(self):
        from scriptneko.project_packages.archive import write_stream_member
        import io
        class Stream(io.BytesIO):
            def read(self, count=-1):
                self_limit = 1024 * 1024
                if count < 0 or count > self_limit:
                    raise AssertionError('Unbounded native archive allocation')
                return super().read(count)
        data = b'raw native bytes' * 200000
        files = {}
        directory = self.fixture.root / 'streamed'
        directory.mkdir()
        write_stream_member(directory, 'native/test.bin', Stream(data), files,
                            size=len(data), digest=sha256(data).hexdigest(), limits=PackageLimits(), kind='native')
        self.assertEqual((directory / 'native/test.bin').stat().st_size, len(data))

    def test_expanded_duplicate_native_references_remain_bounded(self):
        package = self.package()
        with self.assertRaises(PackageError) as error:
            native_game_assets.validate(package.native_game_assets, package.files, package.sections, metadata=package.metadata, max_bytes=1)
        self.assertEqual(error.exception.code, 'too_large')

    def test_staging_budget_counts_content_addressed_source_aliases(self):
        package = self.package()
        physical = sum(item['size'] for item in package.files.values())
        workspace = package.native_game_assets['workspace']
        scenarios = sum(asset['native_size'] for asset in workspace['assets'] if asset['kind'] == 'dialogue')
        self.assertEqual(package.staging_bytes, physical + scenarios)
        original = workspace['sources'][0]
        source = deepcopy(original)
        source['name'] = 'duplicate.int'
        source['original_path'] = 'originals/' + sha256(source['name'].encode()).hexdigest()[:16] + '.bin'
        declared = deepcopy(workspace['profile']['sources'][0])
        declared['name'] = source['name']
        declared['rules'] = [{'pattern': '*', 'kind': 'passthrough', 'codec': None}]
        workspace['profile']['sources'].append(declared)
        workspace['sources'].append(source)
        original_reference = package.native_game_assets['originals'][original['original_path']]
        package.native_game_assets['originals'][source['original_path']] = original_reference
        native_game_assets.validate(package.native_game_assets, package.files, package.sections, metadata=package.metadata)
        self.assertEqual(sum(item['size'] for item in package.files.values()), physical)
        self.assertEqual(package.staging_bytes, physical + scenarios + original['size'])
        logical_native = sum(item['size'] for item in workspace['sources']) + scenarios
        with self.assertRaises(PackageError) as error:
            native_game_assets.validate(package.native_game_assets, package.files, package.sections, metadata=package.metadata,
                                       max_bytes=logical_native - 1)
        self.assertEqual(error.exception.code, 'too_large')

    def test_native_staging_keeps_disk_reserve_during_extraction(self):
        package = self.package()
        destination = self.fixture.destination()
        imported = self.engine.apply(destination, package, project_id='disk-clone', folder='DiskClone')
        with patch('scriptneko.project_packages.archive.shutil.disk_usage') as usage:
            usage.return_value.free = 1
            with self.assertRaises(PackageError) as error:
                self.engine.stage(package, self.fixture.root / 'disk-stage', imported.id_maps, native=imported.native)
        self.assertEqual(error.exception.code, 'too_large')

    def test_non_path_native_references_are_rejected(self):
        package = self.package()
        value = deepcopy(package.native_game_assets)
        first = next(iter(value['originals']))
        value['originals'][first] = []
        with self.assertRaises(PackageError) as error:
            native_game_assets.validate(value, package.files, package.sections, metadata=package.metadata)
        self.assertEqual(error.exception.code, 'invalid')

    def test_old_project_package_version_is_rejected_without_compatibility_branch(self):
        package = self.package()
        inventory = {key: object() for key in ('manifest.json', *package.files)}
        for version in (1, 2, 3):
            manifest = deepcopy(package.manifest)
            manifest['version'] = version
            with self.subTest(version=version), self.assertRaises(PackageError):
                self.engine._manifest(manifest, inventory)

    def test_language_binding_is_checked_at_all_portable_boundaries_without_codecs(self):
        package = self.package()
        metadata = deepcopy(package.metadata)
        metadata['target_locale'] = 'es'
        with self.assertRaises(PackageError):
            native_game_assets.validate(package.native_game_assets, package.files, package.sections, metadata=metadata)
        # A new valid ZIP checksum does not authorize relabeling native data.
        def changed_metadata(values):
            self.fixture.change_data(values, 'data/project.json', json.dumps(metadata).encode())
        with self.assertRaises(PackageError):
            self.engine.preview(self.fixture.rewrite(package, changed_metadata))
        # Apply and stage independently revalidate the immutable ZIP. They
        # discard altered in-process metadata instead of adopting its pair.
        package.metadata['target_locale'] = 'es'
        destination = self.fixture.destination()
        imported = self.engine.apply(destination, package, project_id='safe-language', folder='SafeLanguage')
        self.assertEqual(imported.metadata['target_locale'], 'pl')
        staged = self.engine.stage(package, self.fixture.root / 'safe-stage', imported.id_maps, native=imported.native)
        self.assertEqual(load_workspace(staged.native / 'workspace').native_context.target_locale, 'pl')

    def test_capture_rejects_missing_or_different_language_intent(self):
        for key, value in (('source_locale', 'en'), ('target_locale', 'es')):
            changed = self.metadata | {key: value}
            self.fixture.conn.execute('UPDATE projects SET metadata=? WHERE id=?',
                                      (json.dumps(changed), self.fixture.project))
            self.fixture.conn.commit()
            with self.subTest(key=key), self.assertRaises(PackageError):
                self.package(name='bad-capture-' + key + '.zip')

    def test_capture_requires_the_workspace_verified_against_original_intent(self):
        self.source['manifest_sha256'] = '0' * 64
        with self.assertRaises(PackageError) as error:
            self.package(name='replaced-workspace.zip')
        self.assertIn('binding', str(error.exception))

    def test_current_portable_reader_has_no_workspace_v1_fallback(self):
        package = self.package()
        value = deepcopy(package.native_game_assets)
        value['workspace']['api_version'] = 1
        del value['workspace']['native_context']
        with self.assertRaises(PackageError):
            native_game_assets.validate(value, package.files, package.sections, metadata=package.metadata)

    def test_structured_data_budget_is_independent_of_large_native_byte_limit(self):
        package = self.package()
        self.engine.limits = PackageLimits(max_data_bytes=1)
        with self.assertRaises(PackageError) as error:
            self.engine.preview(package.path)
        self.assertEqual(error.exception.code, 'too_large')
