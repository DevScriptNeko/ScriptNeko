# SPDX-License-Identifier: GPL-3.0-only
"""Exact recipe selectors and owned 7.1 facade filesystem-host round trips."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from plugins.vn_renpy_container.compiled import CompiledRpycLiterals
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.game_assets.workspace import create_workspace, export_workspace
from scriptneko.game_patches import delta
from scriptneko.sdk import NativePackageContext
import test_gierki_added_renpy_profiles as profiles
import test_gierki_added_renpy_dialects as literals
from test_rewrite_renpy_container import fixture as rpa_fixture

EXPECTED={
    'profile_sound_of_drop_localization':{'tl/english/common.rpyc','tl/english/scenario/3-03.rpyc','tl/english/scenario/S-1.rpyc'},
    'profile_shinrai_localization':{'chapter1.rpyc','chapter2.rpyc','chapter3.rpyc','chapter4.rpyc','chapter5.rpyc'},
}
FACADE='vn_renpy_container:rpyc-editable'
FACADE_PROFILE_VERSION='1.2.0'


def facade_profile(package):
    folder, manifest, _ = profiles.current(package)
    identity = f'{package}:steam-windows-exact-v1'
    profile, = (entry for entry in read_profile_bundle(folder, manifest)
                if (entry.profile_id, entry.version) == (identity, FACADE_PROFILE_VERSION))
    return manifest, profile


class CurrentProfiles(unittest.TestCase):
    def setUp(self):
        fixture=profiles.AddedRenpyProfiles()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.assets,self.formats=fixture.assets,fixture.formats

    def test_exact_eight_selectors_versions_and_zero_opaque_parent_rules(self):
        total=0
        for package,wanted in EXPECTED.items():
            with self.subTest(package=package):
                manifest, profile = facade_profile(package)
                self.assertIn(profile.profile_id, manifest['game_profiles'])
                dialogue=[rule for source in profile.sources for rule in source.rules if rule.kind=='dialogue']
                actual={rule.pattern for rule in dialogue if rule.codec.codec_id==FACADE}
                self.assertEqual(actual,wanted)
                self.assertEqual(len([r for r in dialogue if r.codec.codec_id==FACADE]),len(wanted))
                self.assertTrue(all(r.codec.codec_id=='vn_renpy_container:rpyc' for r in dialogue if r.pattern not in wanted))
                self.assertEqual(len(dialogue),61 if 'sound_of_drop' in package else 11)
                self.assertIs(manifest['enabled_by_default'],False)
                total+=len(actual)
        self.assertEqual(total,8)

    def test_two_exact_dialects_FileIO_import_excludes_opaque_edit_fresh_and_delta(self):
        context=NativePackageContext('en','pl')
        for package,wanted in EXPECTED.items():
            with self.subTest(package=package):
                _, profile = facade_profile(package)
                original=next(s for s in profile.sources if s.name=='game/archive.rpa')
                rule=next(r for r in original.rules if r.pattern in wanted)
                config=dict(rule.codec.config)
                raw=literals.fixture([
                    literals.say(literals.text('Owned editable')),
                    literals.say(literals.text('Owned opaque shared')+b'q\x01'),
                    literals.symbolic(b'('+literals.binary(b'key')+b'h\x01u'),
                ],config['variant'])
                parent=CompiledRpycLiterals().parse(raw,config)
                self.assertEqual([u.source for u in parent.units],['Owned editable','Owned opaque shared'])
                self.assertEqual([s.editable for s in parent.state.spans],[True,False])
                archive=rpa_fixture([(rule.pattern,raw),('owned/opaque.bin',b'Owned unselected payload')],protocol=2)
                selected=replace(profile,sources=(replace(original,sha256=sha256(archive).hexdigest()),))
                with tempfile.TemporaryDirectory(prefix='owned-current8-host-') as temporary:
                    root=Path(temporary);sources=root/'sources';path=sources/original.name
                    path.parent.mkdir(parents=True);path.write_bytes(archive)
                    def imported(base,declared,target):
                        with (base/original.name).open('rb',buffering=0) as held:
                            return create_workspace({original.name:held},declared,target,self.assets,self.formats,
                                context=context,import_kinds=['dialogue'],reserve_bytes=0)
                    workspace=imported(sources,selected,root/'workspace')
                    self.assertEqual(len(workspace.manifest['assets']),1)
                    asset=workspace.manifest['assets'][0]
                    self.assertEqual(asset['units'],1)
                    document=self.formats.parse(FACADE,(workspace.root/asset['document_path']).read_bytes(),config)
                    self.assertEqual([u.source for u in document.units],['Owned editable'])
                    self.assertEqual(document.state.opaque_units,1)
                    noop=export_workspace(workspace.root,root/'noop',self.assets,self.formats,reserve_bytes=0)
                    self.assertEqual((noop.root/original.name).read_bytes(),archive)
                    translated=self.formats.render(document,{document.units[0].key:'Owned translated Ś日本語'},config)
                    exported=export_workspace(workspace.root,root/'edited',self.assets,self.formats,
                        document_replacements={asset['document_path']:translated},reserve_bytes=0)
                    output=(exported.root/original.name).read_bytes()
                    self.assertEqual(output[34:len(archive)],archive[34:])
                    fresh_profile=replace(selected,sources=(replace(selected.sources[0],sha256=sha256(output).hexdigest()),))
                    fresh=imported(exported.root,fresh_profile,root/'fresh')
                    native=(fresh.root/fresh.manifest['assets'][0]['document_path']).read_bytes()
                    self.assertEqual([u.source for u in self.formats.parse(FACADE,native,config).units],['Owned translated Ś日本語'])
                    fresh_parent=CompiledRpycLiterals().parse(native,config)
                    self.assertEqual(fresh_parent.units[1],parent.units[1])
                    encoded,decoded=BytesIO(),BytesIO()
                    delta.encode(BytesIO(archive),BytesIO(output),encoded,original_size=len(archive),output_size=len(output))
                    delta.decode(BytesIO(archive),BytesIO(encoded.getvalue()),decoded,original_size=len(archive),output_size=len(output))
                    self.assertEqual(decoded.getvalue(),output)
                    self.assertEqual(path.read_bytes(),archive)


if __name__=='__main__':unittest.main()
