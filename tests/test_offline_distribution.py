"""Offline packaging trust boundaries use synthetic archives, never user data."""
from pathlib import Path
import hashlib
import importlib.util
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
import build_offline_release as builder
from offline_distribution import combined_review_path, inventory_hashes, verify
from offline_dependency_review import (LEGACY_REVIEW_PATH, RC1_REVIEW_PATH, RC1_WINDOWS_REVIEW_PATH,
                                       V101_REVIEW_PATH, V101_WINDOWS_REVIEW_PATH,
                                       REVIEW_PATH, WINDOWS_REVIEW_PATH, V1_REVIEW_PATH, V1_WINDOWS_REVIEW_PATH)
from offline_runtime import collect_files, portable_windows_records
import source_archive


def sha(raw):return hashlib.sha256(raw).hexdigest()


def windows_pe(subsystem=2):
    # Synthetic headers only; this fixture is never executed.
    raw=bytearray(512);raw[:2]=b'MZ';struct.pack_into('<I',raw,0x3c,128)
    raw[128:132]=b'PE\x00\x00';struct.pack_into('<H',raw,132,0x8664)
    struct.pack_into('<H',raw,148,240);struct.pack_into('<H',raw,152,0x20b)
    struct.pack_into('<H',raw,220,subsystem)
    return bytes(raw)


def test_review_selection_preserves_the_strictest_available_record_for_each_platform():
    files = {LEGACY_REVIEW_PATH}
    assert combined_review_path(files) == LEGACY_REVIEW_PATH
    files.update({RC1_REVIEW_PATH, RC1_WINDOWS_REVIEW_PATH})
    assert combined_review_path(files) == RC1_REVIEW_PATH
    assert combined_review_path(files, windows_only=True) == RC1_WINDOWS_REVIEW_PATH
    files.update({V1_REVIEW_PATH, V1_WINDOWS_REVIEW_PATH})
    assert combined_review_path(files) == V1_REVIEW_PATH
    assert combined_review_path(files, windows_only=True) == V1_WINDOWS_REVIEW_PATH
    files.update({V101_REVIEW_PATH, V101_WINDOWS_REVIEW_PATH})
    assert combined_review_path(files) == V101_REVIEW_PATH
    assert combined_review_path(files, windows_only=True) == V101_WINDOWS_REVIEW_PATH
    files.update({REVIEW_PATH, WINDOWS_REVIEW_PATH})
    assert combined_review_path(files) == REVIEW_PATH
    assert combined_review_path(files, windows_only=True) == WINDOWS_REVIEW_PATH


class OfflineDistributionTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.base=Path(self.temp.name)
        self.root=self.base/'source';self.root.mkdir();self.launcher=self.base/'launcher';self.launcher.mkdir()
        files={'LICENSE':b'GPL synthetic fixture','pyproject.toml':b'[project]\nversion="0.test"\n','uv.lock':b'lock fixture'}
        for name in ['tools/offline_boot.py','tools/offline_launcher.py','tools/build_offline_launcher.py','tools/offline_runtime.py','tools/build_offline_release.py','tools/offline_distribution.py','tools/offline_dependency_review.py','tools/source_archive.py','tools/user_distribution.py','tools/game-patcher/requirements.txt',
                     'tools/offline_splash.py','tools/launcher_assets/scriptneko.ico','tools/launcher_assets/PROVENANCE.json',
                     'appearance/neko/logo.svg','tools/build_launcher_assets.cjs','tools/launcher_assets/scriptneko-icon.png',
                     'appearance/neko/logo-transparent.svg','tools/derive_brand_logo.py',
                     'appearance/neko/logo-mascot.svg','tools/launcher_assets/scriptneko-mascot.png']:
            files[name]=('fixture '+name).encode()
        files['tools/vendor/fixture-runtime/complete-source.tar']=b'synthetic full corresponding source'
        files.update({'tests/test_private_fixture.py':b'# retained preferred-source test',
            'docs/development/internal.md':b'Internal report retained only in full source',
            'docs/security/report.md':b'Internal security report retained only in full source',
            'docs/en/README.md':b'Full developer and user Markdown',
            'docs/user-site/index.html':b'<html>User manual only</html>',
            'docs/user-site/build.json':b'{"internal_build_metadata":true}',
            'docs/licenses/ASSETS.md':b'fixture asset provenance',
            'docs/licenses/assets.json':b'{}',
            'tools/distribution/SOURCE.txt':b'Extract ScriptNeko-source.zip for full source',
            'SOURCE.txt':b'Original source checkout instructions'})
        files[REVIEW_PATH]=b'{}'
        self.provenance={}
        for target in ('windows-x86_64','linux-x86_64'):
            python='python.exe'if target.startswith('windows')else'bin/python3'
            exe=b'MZ'if target.startswith('windows')else b'\x7fELF'
            evidence=dict(format=1,target=target,python='3.14.8',base_files={python:sha(exe)},files={'LICENSE.txt':sha(b'fixture Python notice')},omitted_modules=[])
            self.provenance[target]=evidence
            files['tools/vendor/python-runtime/'+target+'/manifest.json']=json.dumps(evidence).encode()
            files['tools/vendor/python-runtime/'+target+'/LICENSE.txt']=b'fixture Python notice'
        for name,raw in files.items():
            p=self.root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(raw)
        (self.root/'source-manifest.json').write_text(json.dumps({'files':list(files),'trees':{}}))
        (self.launcher/'ScriptNeko.exe').write_bytes(windows_pe())
        (self.launcher/'THIRD_PARTY_NOTICES.txt').write_bytes(b'fixture bootloader exception')
        info={'format':2,'platform':'windows-x86_64','console':False,'windows_subsystem':2,'normal_child_console':False,
              'splash_backend':'win32-gdi','readiness':'owned-child-cli-milestone-and-healthz','icon_sha256':sha(files['tools/launcher_assets/scriptneko.ico']),'executable_sha256':sha((self.launcher/'ScriptNeko.exe').read_bytes()),'notices_sha256':sha((self.launcher/'THIRD_PARTY_NOTICES.txt').read_bytes()),'source_files':{name:sha(files[name])for name in ['tools/offline_launcher.py','tools/offline_splash.py','tools/build_offline_launcher.py','tools/game-patcher/requirements.txt','tools/launcher_assets/scriptneko.ico','tools/launcher_assets/PROVENANCE.json','appearance/neko/logo.svg','tools/build_launcher_assets.cjs','tools/launcher_assets/scriptneko-icon.png','appearance/neko/logo-transparent.svg','tools/derive_brand_logo.py','appearance/neko/logo-mascot.svg','tools/launcher_assets/scriptneko-mascot.png','pyproject.toml']}}
        (self.launcher/'launcher.json').write_text(json.dumps(info))
        self.win=self.runtime('windows-x86_64');self.linux=self.runtime('linux-x86_64')
        self.review_fixture()

    def test_graphical_launcher_cannot_omit_svg_conversion_source_inputs(self):
        receipt_path=self.launcher/'launcher.json';original=json.loads(receipt_path.read_text())
        for index,name in enumerate(('appearance/neko/logo.svg','tools/build_launcher_assets.cjs',
                                     'tools/launcher_assets/scriptneko-icon.png','appearance/neko/logo-transparent.svg',
                                     'tools/derive_brand_logo.py','appearance/neko/logo-mascot.svg',
                                     'tools/launcher_assets/scriptneko-mascot.png','pyproject.toml')):
            receipt=json.loads(json.dumps(original));del receipt['source_files'][name]
            receipt_path.write_text(json.dumps(receipt))
            destination=self.base/('missing-icon-source-'+str(index)+'.zip')
            with self.assertRaisesRegex(ValueError,'exact editable source'):
                builder.build(destination,self.win,self.linux,self.launcher,root=self.root)
            self.assertFalse(destination.exists())
        receipt_path.write_text(json.dumps(original))

    def runtime(self,target,**overrides):
        python='python.exe'if target.startswith('windows')else'bin/python3';files={python:b'MZ'if target.startswith('windows')else b'\x7fELF','LICENSE.txt':b'fixture Python notice'}
        value=dict(format=1,target=target,python=python,python_version='3.14.8',native_build_source=self.provenance[target],lock_sha256=sha(b'lock fixture'),files={k:sha(v)for k,v in files.items()},modes={k:0o755 if k==python else 0o644 for k in files},notices=['LICENSE.txt'],packages=[{'name':'fixture','version':'1'}]);value.update(overrides)
        files['build-notices/LICENSE.txt']=b'fixture Python notice';files['build-notices/manifest.json']=json.dumps(self.provenance[target]).encode()
        value['files'].update({k:sha(v)for k,v in files.items()});value['modes'].update({k:0o644 for k in files if k.startswith('build-notices/')})
        path=self.base/(target+'-'+str(len(list(self.base.iterdir())))+'.zip')
        with zipfile.ZipFile(path,'x')as archive:
            for name,raw in files.items():archive.writestr(name,raw)
            archive.writestr('RUNTIME.json',json.dumps(value))
        return path

    def review_fixture(self):
        material='tools/vendor/fixture-runtime/complete-source.tar'
        record=dict(schema_version=1,status='scoped-requirements-verified',review_id='synthetic-offline-review',
            legal_guarantee=False,open_gates=[],materials={material:sha((self.root/material).read_bytes())},
            targets={},resolved_gates=[dict(id='native-sources',status='closed',evidence=[material])])
        for target,path in [('windows-x86_64',self.win),('linux-x86_64',self.linux)]:
            with zipfile.ZipFile(path)as archive:
                raw=archive.read('RUNTIME.json');value=json.loads(raw)
            record['targets'][target]=dict(runtime_manifest_sha256=sha(raw),
                required_files={'LICENSE.txt':value['files']['LICENSE.txt']},package_versions={'fixture':'1'})
        (self.root/REVIEW_PATH).write_text(json.dumps(record),encoding='utf8')

    def build(self,output=None):
        with patch.object(builder,'verify_materials',return_value={'synthetic':True}):
            return builder.build(output or self.base/'release.zip',self.win,self.linux,self.launcher,root=self.root)

    def extract(self):
        self.build();out=self.base/'unpacked';out.mkdir()
        with zipfile.ZipFile(self.base/'release.zip')as archive:archive.extractall(out)
        return out

    def windows_fixture(self):
        source = self.root/'source-manifest.json'
        data = json.loads(source.read_bytes())
        data['files'].extend([WINDOWS_REVIEW_PATH, 'tools/windows_local.py'])
        source.write_text(json.dumps(data))
        (self.root/'tools/windows_local.py').write_text('# synthetic Windows entry')
        record = json.loads((self.root/REVIEW_PATH).read_bytes())
        del record['targets']['linux-x86_64']
        record['review_id'] = 'windows-only-fixture'
        (self.root/WINDOWS_REVIEW_PATH).write_text(json.dumps(record))
        receipt = self.launcher/'launcher.json'
        info = json.loads(receipt.read_bytes())
        info.update(application_version='0.test', version_source_sha256=info['source_files']['pyproject.toml'],
                    version_resource_sha256=sha(b'{"version":"0.test"}\n'), network_downloader=False)
        receipt.write_text(json.dumps(info))

    def build_windows(self):
        with patch.object(builder, 'verify_materials', return_value={'synthetic':True}):
            return builder.build(self.base/'win.zip', self.win, None, self.launcher,
                                 root=self.root, windows_only=True)

    def test_large_windows_inventory_keeps_order_and_propagates_read_errors(self):
        names = {str(i): self.root/'LICENSE' for i in reversed(range(131))}
        sequential = inventory_hashes(names)
        self.assertEqual(list(inventory_hashes(names, parallel=True).items()), list(sequential.items()))
        names['80'] = self.root/'missing'
        with self.assertRaises(FileNotFoundError):
            inventory_hashes(names, parallel=True)

    def test_windows_only_uses_exact_review_and_matching_launcher(self):
        self.windows_fixture()
        built = self.build_windows()
        self.assertEqual(built['release_review']['record_path'], WINDOWS_REVIEW_PATH)
        out = self.base/'windows'
        with zipfile.ZipFile(self.base/'win.zip') as archive:
            archive.extractall(out)
        result = verify(out, pristine=True)
        self.assertEqual(result['targets'], ['windows-x86_64'])
        self.assertEqual(result['distribution'], 'offline-windows')
        self.assertFalse((out/'Start.sh').exists())
        self.assertFalse((out/'system/runtime/linux-x86_64').exists())
        for name in ['README.txt', 'SOURCE.txt', 'THIRD_PARTY_NOTICES.txt']:
            text = (out/name).read_text('utf8')
            self.assertIn('0.test', text)
            self.assertNotIn('system/runtime/linux-x86_64', text)
        manifest = out/'RELEASE.json'
        original = json.loads(manifest.read_bytes())
        for change in ({'targets':['windows-x86_64','linux-x86_64']},
                       {'format':3}, {'distribution':'offline-bundled'}):
            manifest.write_text(json.dumps({**original, **change}))
            with self.assertRaisesRegex(ValueError, 'targets'):
                verify(out)
        path = 'system/launcher/launcher.json'
        receipt = json.loads((out/path).read_bytes())
        receipt['application_version'] = 'wrong'
        (out/path).write_text(json.dumps(receipt))
        original['files'][path] = sha((out/path).read_bytes())
        manifest.write_text(json.dumps(original))
        with self.assertRaisesRegex(ValueError, 'launcher version'):
            verify(out)

    def test_windows_cannot_inherit_other_platform_review_or_skip_runtime(self):
        self.windows_fixture()
        with self.assertRaisesRegex(ValueError, 'explicitly'):
            builder.build(self.base/'release.zip', self.win, None, self.launcher, root=self.root)
        with self.assertRaisesRegex(ValueError, 'explicitly'):
            builder.build(self.base/'release.zip', self.win, self.linux, self.launcher,
                          root=self.root, windows_only=True)
        (self.root/WINDOWS_REVIEW_PATH).write_bytes((self.root/REVIEW_PATH).read_bytes())
        with self.assertRaisesRegex(ValueError, 'runtime targets'):
            self.build_windows()
        self.assertFalse((self.base/'win.zip').exists())

    def test_windows_build_rejects_stale_version_resource(self):
        self.windows_fixture()
        path = self.launcher/'launcher.json'
        info = json.loads(path.read_bytes())
        info['version_resource_sha256'] = '0'*64
        path.write_text(json.dumps(info))
        with self.assertRaisesRegex(ValueError, 'launcher version'):
            self.build_windows()
        self.assertFalse((self.base/'win.zip').exists())

    def test_windows_portable_records_omit_only_nonshipped_console_scripts(self):
        path = self.base/'RECORD'
        name = 'Lib/site-packages/demo.dist-info/RECORD'
        console = '../../Scripts/demo.exe'
        shipped = b'"demo,x.pyd",sha256=real,55\ndemo.dist-info/RECORD,,\n'
        original = b'../../Scripts/demo.exe,sha256=path-dependent,101\n' + shipped
        path.write_bytes(original)
        audit = {'packages':[{'native_artifacts':[{'path':console},{'path':'demo,x.pyd'}]}]}
        self.assertEqual(portable_windows_records({name:path}, audit), {name:shipped})
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(audit['native_artifacts'], 1)
        self.assertEqual(audit['omitted_console_wrappers'], [console])
        self.assertEqual(audit['packages'][0]['native_artifacts'], [{'path':'demo,x.pyd'}])
        with self.assertRaisesRegex(ValueError, 'unexpectedly included'):
            portable_windows_records({name:path,'Scripts/demo.exe':path}, audit)

    def legacy_extract(self):
        """Reconstruct the historical format3 layout from the same tiny closure."""
        out=self.extract();app=out/'system/app'
        outer=json.loads((out/'RELEASE.json').read_bytes())
        inner=json.loads((app/'RELEASE.json').read_bytes())
        with zipfile.ZipFile(app/'ScriptNeko-source.zip')as archive:
            source=json.loads(archive.read('SNAPSHOT_HASHES.json'))
            raw={name:archive.read(name)for name in source}
        shutil.rmtree(app);app.mkdir()
        for name,data in raw.items():
            path=app/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(data)
        inner.update(format=1,files=source,source_delivery=inner.pop('source_material'))
        (app/'RELEASE.json').write_text(json.dumps(inner))
        outer['format']=3
        outer['source_delivery']=dict(delivery='same-package-source',root='system/app',instructions='SOURCE.txt')
        outer['files']={name:digest for name,digest in outer['files'].items()if not name.startswith('system/app/')}
        outer['files'].update({'system/app/'+name:sha(data)for name,data in raw.items()})
        outer['files']['system/app/RELEASE.json']=sha((app/'RELEASE.json').read_bytes())
        (out/'RELEASE.json').write_text(json.dumps(outer))
        return out

    def rehash_installed(self,out,inner):
        app=out/'system/app';path=out/'RELEASE.json';outer=json.loads(path.read_bytes())
        for name in inner['files']:
            inner['files'][name]=sha((app/name).read_bytes())
        (app/'RELEASE.json').write_text(json.dumps(inner))
        outer['files']={name:digest for name,digest in outer['files'].items()if not name.startswith('system/app/')}
        outer['files'].update({'system/app/'+name:digest for name,digest in inner['files'].items()})
        outer['files']['system/app/RELEASE.json']=sha((app/'RELEASE.json').read_bytes())
        outer['source_delivery']=inner['source_delivery']
        path.write_text(json.dumps(outer))

    def test_two_targets_share_one_source_and_verify_every_file(self):
        out=self.extract();result=verify(out,pristine=True)
        self.assertEqual(result['targets'],['windows-x86_64','linux-x86_64'])
        self.assertIs(result['legal_guarantee'],False)
        self.assertEqual(result['release_review']['status'],'scoped-requirements-verified')
        outer=json.loads((out/'RELEASE.json').read_bytes())
        self.assertNotIn('public_redistribution_clearance',outer)
        self.assertTrue((out/'ScriptNeko.exe').is_file());self.assertFalse((out/'Install.ps1').exists())
        self.assertFalse((out/'Start.ps1').exists());self.assertTrue((out/'system/launcher/Start.ps1').is_file())
        self.assertEqual(outer['format'],4)
        app=out/'system/app'
        self.assertFalse((app/'tests').exists())
        self.assertFalse((app/'docs/development').exists())
        self.assertFalse((app/'docs/security').exists())
        self.assertFalse((app/'docs/en').exists())
        self.assertFalse((app/'docs/site/build.json').exists())
        self.assertEqual((app/'docs/site/index.html').read_bytes(),b'<html>User manual only</html>')
        self.assertEqual((app/'SOURCE.txt').read_bytes(),(self.root/'tools/distribution/SOURCE.txt').read_bytes())
        with zipfile.ZipFile(app/'ScriptNeko-source.zip')as archive:
            self.assertIn('tests/test_private_fixture.py',archive.namelist())
            self.assertIn('docs/development/internal.md',archive.namelist())
            self.assertIn('docs/security/report.md',archive.namelist())
            self.assertEqual(archive.read('SOURCE.txt'),b'Original source checkout instructions')
            self.assertEqual(archive.read('docs/user-site/index.html'),(app/'docs/site/index.html').read_bytes())
        installed=json.loads((app/'source-manifest.json').read_bytes())
        self.assertEqual(set(installed['files']),set(json.loads((app/'RELEASE.json').read_bytes())['files']))
        self.assertEqual(installed['trees'],{})

    def test_reviewed_historical_format3_still_verifies_complete_loose_source(self):
        out=self.legacy_extract()
        self.assertEqual(verify(out,pristine=True)['release_review']['status'],'scoped-requirements-verified')

    def test_rehashed_alias_cannot_differ_from_its_archived_source(self):
        out=self.extract();app=out/'system/app'
        inner=json.loads((app/'RELEASE.json').read_bytes())
        (app/'docs/site/index.html').write_bytes(b'<html>unreviewed replacement</html>')
        self.rehash_installed(out,inner)
        with self.assertRaisesRegex(ValueError,'projection differs'):
            verify(out)

    def test_rehashed_loose_test_cannot_expand_the_installed_projection(self):
        out=self.extract();app=out/'system/app';path=app/'tests/extra.py'
        path.parent.mkdir();path.write_bytes(b'# must not be installed')
        inner=json.loads((app/'RELEASE.json').read_bytes())
        inner['files']['tests/extra.py']=sha(path.read_bytes())
        self.rehash_installed(out,inner)
        with self.assertRaisesRegex(ValueError,'projection differs'):
            verify(out)

    def test_rehashed_nested_archive_corruption_is_detected_without_extraction(self):
        out=self.extract();app=out/'system/app';path=app/'ScriptNeko-source.zip'
        inner=json.loads((app/'RELEASE.json').read_bytes())
        with zipfile.ZipFile(path)as archive:
            files={name:archive.read(name)for name in archive.namelist()}
        files['docs/security/report.md']=b'Changed bytes with old full-source manifest'
        with zipfile.ZipFile(path,'w')as archive:
            for name,data in files.items():archive.writestr(name,data)
        self.rehash_installed(out,inner)
        with self.assertRaisesRegex(ValueError,'archive member changed'):
            verify(out)

    def test_full_source_review_cannot_be_omitted_even_when_nested_metadata_is_recurated(self):
        out=self.extract();app=out/'system/app';path=app/'ScriptNeko-source.zip'
        inner=json.loads((app/'RELEASE.json').read_bytes())
        with zipfile.ZipFile(path)as archive:
            files={name:archive.read(name)for name in archive.namelist()if name not in (REVIEW_PATH,'SNAPSHOT_HASHES.json')}
        hashes={name:sha(data)for name,data in files.items()}
        with zipfile.ZipFile(path,'w')as archive:
            for name,data in files.items():archive.writestr(name,data)
            archive.writestr('SNAPSHOT_HASHES.json',source_archive.manifest_bytes(hashes))
        inner['source_delivery']=source_archive.delivery(hashes)
        self.rehash_installed(out,inner)
        with self.assertRaisesRegex(ValueError,'Missing allowlisted dependency review'):
            verify(out)

    def test_outer_and_inner_capsule_identity_must_match(self):
        out=self.extract();path=out/'RELEASE.json';outer=json.loads(path.read_bytes())
        outer['source_delivery']['manifest_sha256']='f'*64;path.write_text(json.dumps(outer))
        with self.assertRaisesRegex(ValueError,'metadata disagree'):
            verify(out)

    def test_format4_inner_version_is_a_strict_integer(self):
        out=self.extract();app=out/'system/app'
        inner=json.loads((app/'RELEASE.json').read_bytes())
        for value in (2.0,True,'2'):
            with self.subTest(value=value):
                inner['format']=value
                self.rehash_installed(out,inner)
                with self.assertRaisesRegex(ValueError,'metadata disagree'):
                    verify(out)

    def test_source_capsule_cannot_downgrade_to_loose_format3(self):
        out=self.extract();path=out/'RELEASE.json';outer=json.loads(path.read_bytes())
        outer['format']=3;path.write_text(json.dumps(outer))
        with self.assertRaisesRegex(ValueError,'requires offline format4'):
            verify(out)

    def test_reserved_source_capsule_cannot_bypass_nested_verification_by_erasing_its_metadata(self):
        out=self.extract();app=out/'system/app';path=out/'RELEASE.json'
        outer=json.loads(path.read_bytes());inner=json.loads((app/'RELEASE.json').read_bytes())
        for value in (outer,inner):
            for name in ('source_delivery','source_material','release_review','legal_guarantee'):
                value.pop(name,None)
        outer.update(format=3,public_redistribution_clearance=False);inner['format']=1
        wrapper=out/'system/launcher/Start.ps1';legacy=out/'Start.ps1'
        legacy.write_bytes(wrapper.read_bytes());wrapper.unlink()
        del outer['files']['system/launcher/Start.ps1'];outer['files']['Start.ps1']=sha(legacy.read_bytes())
        for capsule in ('ScriptNeko-source.zip','scriptneko-source.zip'):
            with self.subTest(capsule=capsule):
                if capsule!='ScriptNeko-source.zip':
                    (app/'ScriptNeko-source.zip').rename(app/capsule)
                    inner['files'][capsule]=inner['files'].pop('ScriptNeko-source.zip')
                    outer['files']['system/app/'+capsule]=outer['files'].pop('system/app/ScriptNeko-source.zip')
                (app/'RELEASE.json').write_text(json.dumps(inner))
                outer['files']['system/app/RELEASE.json']=sha((app/'RELEASE.json').read_bytes())
                path.write_text(json.dumps(outer))
                with self.assertRaisesRegex(ValueError,'requires offline format4'):
                    verify(out,pristine=True)

    def test_runtime_projection_cannot_drop_a_required_patcher_source_even_if_the_capsule_retains_it(self):
        name='src/scriptneko/game_patches/source_delivery.py'
        path=self.root/name;path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text("SOURCE_FILES=('LICENSE','docs/licenses/ASSETS.md')\n")
        manifest=self.root/'source-manifest.json';value=json.loads(manifest.read_bytes())
        value['files'].append(name);manifest.write_text(json.dumps(value))
        selected=builder.projection(self.root,{item:'0'*64 for item in value['files']})
        del selected['docs/licenses/ASSETS.md']
        with patch.object(builder,'projection',return_value=selected):
            with self.assertRaisesRegex(ValueError,'exact patcher source closure'):
                self.build()

    def test_missing_review_is_never_published(self):
        (self.root/REVIEW_PATH).unlink()
        with self.assertRaisesRegex(ValueError,'Missing'):
            self.build()
        self.assertFalse((self.base/'release.zip').exists())

    def test_changed_required_source_is_never_published(self):
        (self.root/'tools/vendor/fixture-runtime/complete-source.tar').write_bytes(b'different source')
        with self.assertRaisesRegex(ValueError,'review material'):
            self.build()
        self.assertFalse((self.base/'release.zip').exists())

    def test_valid_but_unreviewed_runtime_is_never_published(self):
        self.win=self.runtime('windows-x86_64',audit={'synthetic_update':True})
        with self.assertRaisesRegex(ValueError,'not bound'):
            self.build()
        self.assertFalse((self.base/'release.zip').exists())

    def test_outer_review_metadata_must_match_the_verified_record(self):
        out=self.extract();p=out/'RELEASE.json';outer=json.loads(p.read_bytes())
        outer['release_review']['record_sha256']='f'*64;p.write_text(json.dumps(outer))
        with self.assertRaisesRegex(ValueError,'review metadata'):
            verify(out)

    def test_new_manifest_cannot_downgrade_by_removing_review_metadata(self):
        out=self.extract();p=out/'RELEASE.json';outer=json.loads(p.read_bytes())
        ip=out/'system/app/RELEASE.json';inner=json.loads(ip.read_bytes())
        for value in (outer,inner):
            value.pop('release_review');value.pop('legal_guarantee')
        outer['public_redistribution_clearance']=False
        ip.write_text(json.dumps(inner));outer['files']['system/app/RELEASE.json']=sha(ip.read_bytes())
        p.write_text(json.dumps(outer))
        with self.assertRaisesRegex(ValueError,'Missing scoped'):
            verify(out)

    def test_original_format3_is_readable_but_its_claim_cannot_grant_legal_clearance(self):
        out=self.legacy_extract();p=out/'RELEASE.json';outer=json.loads(p.read_bytes())
        ip=out/'system/app/RELEASE.json';inner=json.loads(ip.read_bytes())
        for value in (outer,inner):
            value.pop('release_review');value.pop('legal_guarantee')
        del inner['files'][REVIEW_PATH];del outer['files']['system/app/'+REVIEW_PATH]
        (out/'system/app'/REVIEW_PATH).unlink()
        outer['public_redistribution_clearance']=True
        wrapper=out/'system/launcher/Start.ps1';legacy=out/'Start.ps1'
        legacy.write_bytes(wrapper.read_bytes());wrapper.unlink()
        del outer['files']['system/launcher/Start.ps1'];outer['files']['Start.ps1']=sha(legacy.read_bytes())
        ip.write_text(json.dumps(inner));outer['files']['system/app/RELEASE.json']=sha(ip.read_bytes())
        p.write_text(json.dumps(outer));result=verify(out,pristine=True)
        self.assertIs(result['legal_guarantee'],False)
        self.assertEqual(result['release_review']['status'],'unreviewed-legacy')

    def test_reviewed_release_cannot_add_a_contradictory_legacy_legal_claim(self):
        out=self.extract();p=out/'RELEASE.json';outer=json.loads(p.read_bytes())
        outer['public_redistribution_clearance']=True;p.write_text(json.dumps(outer))
        with self.assertRaisesRegex(ValueError,'legacy clearance'):
            verify(out)

    def test_console_subsystem_cannot_be_labeled_a_gui_launcher(self):
        path=self.launcher/'ScriptNeko.exe';path.write_bytes(windows_pe(3))
        receipt=self.launcher/'launcher.json';value=json.loads(receipt.read_bytes())
        value['executable_sha256']=sha(path.read_bytes());receipt.write_text(json.dumps(value))
        with self.assertRaisesRegex(ValueError,'graphical Windows subsystem'):
            self.build()
        self.assertFalse((self.base/'release.zip').exists())

    def test_absent_launcher_asset_cannot_be_approved_with_null_hashes(self):
        name='tools/launcher_assets/scriptneko.ico'
        source=self.root/'source-manifest.json';manifest=json.loads(source.read_bytes())
        manifest['files'].remove(name);source.write_text(json.dumps(manifest))
        receipt=self.launcher/'launcher.json';value=json.loads(receipt.read_bytes())
        value['source_files'][name]=None;value['icon_sha256']=None
        receipt.write_text(json.dumps(value))
        with self.assertRaisesRegex(ValueError,'editable source'):
            self.build()
        self.assertFalse((self.base/'release.zip').exists())

    def test_launcher_icon_source_must_match_its_binary_build_receipt(self):
        (self.root/'tools/launcher_assets/scriptneko.ico').write_bytes(b'unreviewed replacement icon')
        with self.assertRaisesRegex(ValueError,'icon differs'):
            self.build()

    def test_runtime_summary_cannot_disagree_with_verified_runtime(self):
        out=self.extract();p=out/'RELEASE.json';outer=json.loads(p.read_bytes())
        outer['runtimes'][0]['runtime_manifest_sha256']='0'*64;p.write_text(json.dumps(outer))
        with self.assertRaisesRegex(ValueError,'summaries'):
            verify(out)

    def test_deterministic_for_identical_frozen_inputs(self):
        one=self.base/'one.zip';two=self.base/'two.zip';self.build(one);self.build(two)
        self.assertEqual(one.read_bytes(),two.read_bytes())

    def test_runtime_lock_mismatch_is_not_published(self):
        self.linux=self.runtime('linux-x86_64',lock_sha256='f'*64)
        with self.assertRaisesRegex(ValueError,'mismatch'):self.build()
        self.assertFalse((self.base/'release.zip').exists())

    def test_corrupt_dependency_is_not_published(self):
        with zipfile.ZipFile(self.win)as old:content={name:old.read(name)for name in old.namelist()}
        content['python.exe']=b'changed'
        replacement=self.base/'corrupt.zip'
        with zipfile.ZipFile(replacement,'x')as archive:
            for name,raw in content.items():archive.writestr(name,raw)
        self.win=replacement
        with self.assertRaisesRegex(ValueError,'changed'):self.build()
        self.assertFalse((self.base/'release.zip').exists())

    def test_changed_source_cannot_claim_old_launcher(self):
        (self.root/'tools/offline_launcher.py').write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError,'actual binary'):self.build()

    def test_launcher_requires_preferred_build_source(self):
        p=self.launcher/'launcher.json';x=json.loads(p.read_text());x['source_files']={};p.write_text(json.dumps(x))
        with self.assertRaisesRegex(ValueError,'editable source'):self.build()

    def test_existing_archive_is_never_replaced(self):
        p=self.base/'release.zip';p.write_bytes(b'keep')
        with self.assertRaises(FileExistsError):self.build()
        self.assertEqual(p.read_bytes(),b'keep')

    def test_tampered_runtime_detected_after_extraction(self):
        out=self.extract();(out/'system/runtime/linux-x86_64/bin/python3').write_bytes(b'other')
        with self.assertRaisesRegex(ValueError,'changed'):verify(out)

    def test_pristine_rejects_unlisted_private_data(self):
        out=self.extract();(out/'personal.db').write_bytes(b'private')
        with self.assertRaisesRegex(ValueError,'Unlisted'):verify(out,pristine=True)

    def test_membership_rejects_parent_traversal(self):
        self.linux=self.runtime('linux-x86_64')
        with zipfile.ZipFile(self.linux,'a')as archive:archive.writestr('../personal.db',b'outside')
        with self.assertRaisesRegex(ValueError,'Unsafe'):self.build()

    def test_runtime_links_cannot_pull_external_files(self):
        base=self.base/'python';base.mkdir();external=self.base/'external';external.write_bytes(b'secret')
        try:(base/'link').symlink_to(external)
        except OSError:self.skipTest('Symlink privilege unavailable')
        with self.assertRaisesRegex(ValueError,'escapes'):collect_files(base,self.base/'site',[])

    def test_launchers_do_not_call_network_installers(self):
        self.assertNotIn('pip',builder.START_SH);self.assertNotIn('uv ',builder.START_SH)
        self.assertIn('-I -B',builder.START_SH);self.assertIn('"$@"',builder.START_SH)
        self.assertIn('@AppArgs',builder.START_PS1)

    def test_powershell_wrapper_preserves_saved_port_unless_explicit(self):
        shell=shutil.which('pwsh')or shutil.which('powershell')
        if not shell:self.skipTest('PowerShell unavailable on this platform')
        # Exercise PowerShell's actual argument binding and forwarding without
        # starting a server or reading user data. Only the launcher is a stub.
        launcher=self.base/'capture.ps1'
        launcher.write_text('$args | ConvertTo-Json -Compress\n',encoding='utf8')
        technical=self.base/'system/launcher';technical.mkdir(parents=True)
        wrapper=technical/'Start.ps1'
        outside=self.base/'unrelated-working-directory';outside.mkdir()
        wrapper.write_text(builder.START_PS1.replace("'ScriptNeko.exe'","'capture.ps1'"),encoding='utf8')
        def run(*args):
            result=subprocess.run([shell,'-NoProfile','-NonInteractive','-File',str(wrapper),*args],capture_output=True,text=True,encoding='utf8',timeout=30,cwd=outside)
            self.assertEqual(result.returncode,0,result.stderr)
            return json.loads(result.stdout.strip())
        self.assertEqual(run('-NoBrowser','--print-data-dir'),['--profile','local','--no-browser','--print-data-dir'])
        self.assertEqual(run('-Profile','team','-Port','21403','--print-data-dir'),['--profile','team','--port','21403','--print-data-dir'])


if __name__=='__main__':unittest.main()
