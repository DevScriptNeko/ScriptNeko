# SPDX-License-Identifier: GPL-3.0-only
"""Mixed native containers: stored-byte passthrough is distinct from editing."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import tempfile
import unittest

from plugins.vn_bgi.archive import BgiArc20Codec
from plugins.vn_bgi.cbg_archive import BgiArc20Cbg1Codec
from plugins.vn_bgi.cbg1 import Cbg1ImageCodec, CONFIG as IMAGE
from plugins.vn_bgi.dsc_archive import BgiArc20Dsc1Codec
from plugins.vn_bgi.scenario import BgiScenario, CONFIG as TEXT
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.workspace import create_workspace, export_workspace
from scriptneko.sdk import (CodecRef, GameAssetError, GameAssetRule, GameProfile,
    GameSource, NativePackageContext, decode_png_rgba, encode_rgba_png)
from tests.test_rewrite_bgi_cbg1 import ARC as CBG_ARC, own_archive, own_image
from tests.test_rewrite_bgi_dsc import ARC as DSC_ARC, fixture as dsc_fixture
from tests.test_rewrite_bgi_scenario import fixture as scenario_fixture


def opaque_members():
    cbg2=bytearray(own_image(1,1,1)[0]);cbg2[46:48]=b'\2\0'
    return [('owned-cbg2',bytes(cbg2)),('owned-dsc',dsc_fixture(b'Owned opaque',12,12)),
            ('owned-bse',b'BSE 1.00'+b'Owned opaque bytes'*10),('owned-unknown',b'Owned opaque unknown')]


def assert_unselected(case,codec,config,original,index,output,expected):
    source=BytesIO(output);updated=codec.inspect(source,config)
    case.assertEqual(output[index.state.data_offset:len(original)],original[index.state.data_offset:])
    for member in updated.members[1:]:
        case.assertEqual(member,index.members[int(member.key[7:])])
        sink=BytesIO();codec.read_member(source,updated,member.key,sink,config)
        case.assertEqual(sink.getvalue(),expected[member.name])


class NativePassthroughTests(unittest.TestCase):
    def test_mixed_cbg1_host_edit_preserves_opaque_cbg2_dsc_bse_and_unknown(self):
        image=own_image(3,2,4)[0];opaque=opaque_members();raw=own_archive([('editable',image),*opaque])
        assets,formats=GameAssetRegistry(),FormatRegistry();codec=BgiArc20Cbg1Codec()
        assets.register_archive_codec(codec);assets.register_image_codec(Cbg1ImageCodec())
        profile=GameProfile('owned:cbg-passthrough','1.0.0','Owned','BGI','Synthetic',
            (GameSource('owned.arc',CodecRef(codec.codec_id,'1.0.0',CBG_ARC),
             (GameAssetRule('editable','image',CodecRef(Cbg1ImageCodec.codec_id,'1.0.0',IMAGE)),),sha256(raw).hexdigest()),))
        with tempfile.TemporaryDirectory(prefix='scriptneko-owned-cbg-mixed-')as directory:
            root=Path(directory);workspace=create_workspace({'owned.arc':BytesIO(raw)},profile,root/'workspace',assets,formats,
                context=NativePackageContext('en','en'),reserve_bytes=0)
            untouched=export_workspace(workspace.root,root/'noop',assets,formats,reserve_bytes=0)
            self.assertEqual((untouched.root/'owned.arc').read_bytes(),raw)
            asset=workspace.manifest['assets'][0];frame=asset['frames'][0]
            png=(workspace.root/frame['image_path']).read_bytes();width,height,rgba=decode_png_rgba(png)
            changed=encode_rgba_png(width,height,bytes([rgba[0]^1])+rgba[1:])
            exported=export_workspace(workspace.root,root/'changed',assets,formats,
                image_replacements={frame['image_path']:changed},reserve_bytes=0)
            output=(exported.root/'owned.arc').read_bytes();index=codec.inspect(BytesIO(raw),CBG_ARC)
            assert_unselected(self,codec,CBG_ARC,raw,index,output,dict(opaque))

    def test_mixed_dsc1_host_dialogue_edit_preserves_all_opaque_native_bytes(self):
        script,_=scenario_fixture(['Owned dialogue.']);native=dsc_fixture(script,len(script),len(script))
        opaque=opaque_members()+[('owned-cbg1',own_image(1,1,1)[0])];raw=own_archive([('editable',native),*opaque])
        assets,formats=GameAssetRegistry(),FormatRegistry();codec=BgiArc20Dsc1Codec();adapter=BgiScenario()
        assets.register_archive_codec(codec);formats.register(adapter)
        profile=GameProfile('owned:dsc-passthrough','1.0.0','Owned','BGI','Synthetic',
            (GameSource('owned.arc',CodecRef(codec.codec_id,'1.0.0',DSC_ARC),
             (GameAssetRule('editable','dialogue',CodecRef(adapter.format_id,'1.0.0',TEXT)),),sha256(raw).hexdigest()),))
        with tempfile.TemporaryDirectory(prefix='scriptneko-owned-dsc-mixed-')as directory:
            root=Path(directory);workspace=create_workspace({'owned.arc':BytesIO(raw)},profile,root/'workspace',assets,formats,
                context=NativePackageContext('en','en'),reserve_bytes=0)
            untouched=export_workspace(workspace.root,root/'noop',assets,formats,reserve_bytes=0)
            self.assertEqual((untouched.root/'owned.arc').read_bytes(),raw)
            document=adapter.parse(native,TEXT);changed=adapter.render(document,{document.units[0].key:'Changed dialogue.'},TEXT)
            asset=workspace.manifest['assets'][0]
            exported=export_workspace(workspace.root,root/'changed',assets,formats,
                document_replacements={asset['document_path']:changed},reserve_bytes=0)
            output=(exported.root/'owned.arc').read_bytes();index=codec.inspect(BytesIO(raw),DSC_ARC)
            assert_unselected(self,codec,DSC_ARC,raw,index,output,dict(opaque))

    def test_opaque_read_permission_does_not_admit_edits_or_weaken_old_raw_variant(self):
        for factory,config,native in ((BgiArc20Cbg1Codec,CBG_ARC,own_image(1,1,1)[0]),
                                      (BgiArc20Dsc1Codec,DSC_ARC,dsc_fixture(b'Owned',5,5))):
            with self.subTest(codec=factory.codec_id):
                opaque=b'BSE 1.00'+b'Owned opaque bytes'*20;raw=own_archive([('editable',native),('opaque',opaque)])
                codec=factory();source=BytesIO(raw);index=codec.inspect(source,config)
                sink=BytesIO();codec.read_member(source,index,index.members[1].key,sink,config)
                self.assertEqual(sink.getvalue(),opaque)
                for key,replacement in ((index.members[1].key,native),(index.members[0].key,opaque)):
                    output=BytesIO()
                    with self.assertRaises(GameAssetError):codec.rebuild(source,index,{key:BytesIO(replacement)},output,config)
                    self.assertEqual(output.getvalue(),b'')
                original=BgiArc20Codec();raw_config={'variant':'arc20-raw-v1','name_encoding':'cp932'}
                raw_index=original.inspect(BytesIO(raw),raw_config)
                with self.assertRaises(GameAssetError):original.read_member(BytesIO(raw),raw_index,raw_index.members[0].key,BytesIO(),raw_config)


if __name__=='__main__':unittest.main()
