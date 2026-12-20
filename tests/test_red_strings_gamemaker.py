"""Own generated fixtures only: no game assets, game process or network."""
from io import BytesIO
from hashlib import sha256
import json
from pathlib import Path
import struct
import tempfile
import unittest
from dataclasses import replace

from tests.profile_paths import plugin_path
from plugin_manager import PluginManager
from plugins.vn_gamemaker_red_strings.table import LocalizedTable,VARIANT as TEXT
from plugins.vn_gamemaker_txtr.prefix_archive import FixedPrefixArchive,FixedPrefixArchive8,VARIANT,VARIANT8
from plugins.vn_gamemaker_txtr.prefix_image import FixedPrefixPNG,VARIANT as IMAGE
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.game_assets.workspace import create_workspace,export_workspace
from scriptneko.sdk import FormatError,GameAssetError,NativePackageContext
from tests.test_birth_me_code_graphics import fixture,uniform

def fixture8():
    original,slots=fixture(); raw=bytearray(original)
    # First chunk is the independently generated GEN8 section.
    raw[8+8+1]=15
    struct.pack_into('<4I',raw,8+8+44,1,0,0,505)
    position=8
    while raw[position:position+4]!=b'TXTR':
        position+=8+struct.unpack_from('<I',raw,position+4)[0]
    body=position+8;count=struct.unpack_from('<I',raw,body)[0];table=body+4+count*4
    for ordinal,(start,_,_) in enumerate(slots):
        struct.pack_into('<I',raw,body+4+ordinal*4,table+ordinal*8)
        struct.pack_into('<2I',raw,table+ordinal*8,0,start)
    return bytes(raw),slots,table

class PercentTable(unittest.TestCase):
    def setUp(self):
        self.codec=LocalizedTable();self.cfg={'variant':TEXT}
        self.raw=b'%scene.first%\tHello there\r\n\t\r\n%scene.second%\t100% @friend\n%ui.ok%\tAccept  '

    def test_noop_and_edit_keep_keys_newlines_and_reserved_symbols(self):
        doc=self.codec.parse(self.raw,self.cfg)
        self.assertEqual(len(doc.units),3)
        self.assertEqual(self.codec.render(doc,{},self.cfg),self.raw)
        result=self.codec.render(doc,{'scene.first':'Welcome','scene.second':'Done 100% @friend'},self.cfg)
        self.assertEqual(result,b'%scene.first%\tWelcome\r\n\t\r\n%scene.second%\tDone 100% @friend\n%ui.ok%\tAccept  ')

    def test_rejects_bad_structure_controls_and_forged_snapshots(self):
        for raw in (b'%x%\tgood\n%x%\tduplicate',b'%x%\tgood\nnot a row',b'%x%\tbad\x00',b'\xff'):
            with self.subTest(raw=raw),self.assertRaises(FormatError):self.codec.parse(raw,self.cfg)
        doc=self.codec.parse(self.raw,self.cfg)
        for target in ('changed @friend','bad\rnew row','bad\trow'):
            with self.subTest(target=target),self.assertRaises(FormatError):
                self.codec.render(doc,{'scene.second':target},self.cfg)
        with self.assertRaises(FormatError):self.codec.render(replace(doc,units=doc.units[:-1]),{},self.cfg)
        with self.assertRaises(FormatError):self.codec.render(doc,{'missing':'test'},self.cfg)

    def test_complete_tokens_preserved_and_unknown_markers_are_not_editable(self):
        raw=b'%one%\tHello %name% [cmd:7] @jack $player\n%two%\tUnclear %broken\n'
        doc=self.codec.parse(raw,self.cfg)
        self.assertEqual([u.key for u in doc.units],['one'])
        self.assertIn('opaque_marker',[d.code for d in doc.diagnostics])
        for target in ('Hello %other% [cmd:7] @jack $player','Hello %name% [cmd:8] @jack $player',
                       'Hello %name% [cmd:7] @jill $player','Hello %name% [cmd:7 @jack $player',
                       'Hello %name% [cmd:7] @jack $other','Hello %name% [cmd:7] @jack $player #cmd',
                       'Hello %name% [cmd:7] @jack $player {cmd}','Hello %name% [cmd:7] @jack $player <cmd>',
                       'Hello %name% [cmd:7] @jack $player \\cmd'):
            with self.subTest(target=target),self.assertRaises(FormatError):
                self.codec.render(doc,{'one':target},self.cfg)
        with self.assertRaises(FormatError):self.codec.render(doc,{'two':'Altered %broken'},self.cfg)
        good=self.codec.render(doc,{'one':'Greetings %name% [cmd:7] @jack $player'},self.cfg)
        self.assertIn(b'Greetings %name% [cmd:7] @jack $player',good)

    def test_unqualified_line_markers_and_other_observed_punctuation_are_preserved(self):
        raw='%one%\tFirst¬second & more+text/path_name\n'.encode('utf8')
        doc=self.codec.parse(raw,self.cfg)
        self.assertEqual(doc.units,())
        with self.assertRaises(FormatError):self.codec.render(doc,{'one':'First second & more+text/path_name'},self.cfg)
        with self.assertRaises(FormatError):self.codec.render(doc,{'one':'Other¬line & more+text/path_name'},self.cfg)
        self.assertEqual(self.codec.render(doc,{},self.cfg),raw)
        doc=self.codec.parse(b'%two%\tText & plus+slash/under_score',self.cfg)
        self.assertEqual(doc.units,())
        with self.assertRaises(FormatError):self.codec.render(doc,{'two':'Other & plus+slash/under_score'},self.cfg)

class Txtr8(unittest.TestCase):
    def setUp(self):
        self.raw,self.slots,self.table=fixture8();self.codec=FixedPrefixArchive8();self.cfg={'variant':VARIANT8}

    def test_noop_edit_and_cross_variant_refusal(self):
        src=BytesIO(self.raw); index=self.codec.inspect(src,self.cfg)
        out=BytesIO();self.codec.rebuild(src,index,{},out,self.cfg);self.assertEqual(out.getvalue(),self.raw)
        start,size,png=self.slots[0]
        image=FixedPrefixPNG();icfg={'variant':IMAGE};doc=image.decode(png,icfg)
        changed=image.encode(doc,{doc.frames[0].frame_id:uniform()},icfg)
        out=BytesIO();self.codec.rebuild(src,index,{'texture-0':BytesIO(changed)},out,self.cfg)
        result=out.getvalue();self.assertEqual(result[:start],self.raw[:start]);self.assertEqual(result[start+size:],self.raw[start+size:])
        self.assertEqual(len(self.codec.inspect(BytesIO(result),self.cfg).members),3)
        with self.assertRaises(GameAssetError):FixedPrefixArchive().inspect(BytesIO(self.raw),{'variant':VARIANT})
        with self.assertRaises(GameAssetError):self.codec.inspect(BytesIO(self.raw),{'variant':VARIANT})
        original,_=fixture()
        with self.assertRaises(GameAssetError):self.codec.inspect(BytesIO(original),self.cfg)

    def test_nonzero_flags_and_changed_index_are_refused(self):
        bad=bytearray(self.raw);struct.pack_into('<I',bad,self.table,1)
        with self.assertRaises(GameAssetError):self.codec.inspect(BytesIO(bad),self.cfg)
        index=self.codec.inspect(BytesIO(self.raw),self.cfg)
        with self.assertRaises(GameAssetError):self.codec.rebuild(BytesIO(self.raw),replace(index,codec_id='forged'),{},BytesIO(),self.cfg)

    def test_synthetic_combined_profile_import_export(self):
        root=Path(__file__).resolve().parents[1];folder=plugin_path(root / 'plugins', 'profile_red_strings_local')
        profile=read_profile_bundle(folder,json.loads((folder/'plugin.json').read_text(encoding='utf-8')))[0]
        first=b'%owned.one%\tHello world\r\n%owned.two%\tA second line\r\n'
        second=b'%ui.ok%\tOK\n'; owned={'lang_en.ini':first,'lang_extra_en.ini':second,'data.win':self.raw}
        group,image_source=profile.sources
        group=replace(group,files=tuple(replace(item,sha256=sha256(owned[item.name]).hexdigest()) for item in group.files))
        image_source=replace(image_source,sha256=sha256(self.raw).hexdigest())
        profile=replace(profile,profile_id='owned:red',sources=(group,image_source))
        manager=PluginManager(root/'plugins');self.addCleanup(manager.shutdown)
        assets=GameAssetRegistry();formats=FormatRegistry()
        for name in ('vn_gamemaker_red_strings','vn_gamemaker_txtr'):
            context=manager.load(name)
            for codec in context.archive_codecs.values():assets.register_archive_codec(codec)
            for codec in context.package_codecs.values():assets.register_package_codec(codec)
            for codec in context.image_codecs.values():assets.register_image_codec(codec)
            for codec in context.formats.values():formats.register(codec)
        with tempfile.TemporaryDirectory(prefix='sn-red-owned-') as temp:
            work=Path(temp)
            sources={name:BytesIO(data) for name,data in owned.items()}
            project=create_workspace(sources,profile,work/'project',assets,formats,
                                     context=NativePackageContext('en','pl'),reserve_bytes=0)
            documents=[a for a in project.manifest['assets'] if a['kind']=='dialogue']
            images=[a for a in project.manifest['assets'] if a['kind']=='image']
            self.assertEqual((len(documents),len(images)),(2,3))
            same=export_workspace(project.root,work/'same',assets,formats,reserve_bytes=0)
            for name,data in owned.items():self.assertEqual((same.root/name).read_bytes(),data)
            dialogue=next(x for x in documents if x['member_key']=='main')
            adapter=LocalizedTable();cfg={'variant':TEXT};doc=adapter.parse(first,cfg)
            changed=adapter.render(doc,{'owned.one':'Translated line'},cfg)
            frame=images[0]['frames'][0]
            out=export_workspace(project.root,work/'edited',assets,formats,
                document_replacements={dialogue['document_path']:changed},
                image_replacements={frame['image_path']:uniform()},reserve_bytes=0)
            self.assertEqual((out.root/'lang_en.ini').read_bytes(),changed)
            self.assertEqual((out.root/'lang_extra_en.ini').read_bytes(),second)
            image_index=self.codec.inspect(BytesIO((out.root/'data.win').read_bytes()),self.cfg)
            self.assertEqual(len(image_index.members),3)

if __name__=='__main__':unittest.main()
