"""Owned fixtures: native table replacements must retain non-text bytes."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from plugins.vn_gamemaker_red_strings.table import LocalizedTable, VARIANT
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.workspace import create_workspace, export_workspace
from scriptneko.sdk import (CodecRef, GameAssetError, GameAssetRule, GameProfile,
                            GameSource, NativePackageContext, SingleFileArchiveCodec)


class RedStringsHostIntegrity(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory(prefix='red-host-owned-');self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.raw=b'%one%\tFirst\r\n\t\r\n%two%\tSecond\n'
        self.codec=LocalizedTable();self.config={'variant':VARIANT}
        self.assets=GameAssetRegistry();self.assets.register_archive_codec(SingleFileArchiveCodec('owned:loose'))
        self.formats=FormatRegistry();self.formats.register(self.codec)
        profile=GameProfile('owned:table','1.0.0','Owned','Owned','Owned',(
            GameSource('owned.txt',CodecRef('owned:loose','1.0.0',{'member_name':'owned.txt'}),
                       (GameAssetRule('owned.txt','dialogue',CodecRef(self.codec.format_id,'1.0.0',self.config)),),
                       sha256(self.raw).hexdigest()),))
        self.workspace=create_workspace({'owned.txt':BytesIO(self.raw)},profile,self.root/'work',
            self.assets,self.formats,context=NativePackageContext('en','pl'),import_kinds=['dialogue'],reserve_bytes=0)
        self.path=self.workspace.manifest['assets'][0]['document_path']

    def export(self,raw,name):
        return export_workspace(self.workspace.root,self.root/name,self.assets,self.formats,
                                document_replacements={self.path:raw},reserve_bytes=0)

    def test_valid_edits_and_noop_succeed(self):
        self.assertEqual((self.export(self.raw,'noop').root/'owned.txt').read_bytes(),self.raw)
        parsed=self.codec.parse(self.raw,self.config)
        changed=self.codec.render(parsed,{'one':'Changed'},self.config)
        self.assertEqual((self.export(changed,'edited').root/'owned.txt').read_bytes(),changed)

    def test_rejects_forged_nontext_bytes_even_with_valid_unit_identities(self):
        for number,bad in enumerate((self.raw.replace(b'\t\r\n',b'  \r\n'),
                                     self.raw.replace(b'First',b'Changed').replace(b'\t\r\n',b'  \r\n'))):
            with self.subTest(number=number),self.assertRaises(GameAssetError) as caught:
                self.export(bad,f'bad-{number}')
            self.assertEqual(caught.exception.code,'document_integrity')
            self.assertFalse((self.root/f'bad-{number}').exists())


if __name__=='__main__':unittest.main()
