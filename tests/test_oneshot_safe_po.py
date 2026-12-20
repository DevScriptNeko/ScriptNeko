"""Owned synthetic PO fixtures; no Ruby, game code, network or user assets."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import tempfile
import unittest
import random
import string
from unittest.mock import patch

from PIL import Image
from plugins.vn_oneshot_po.po import parse,plain,quote,quote_parts,split_source
from plugins.vn_oneshot_po.projection import EnglishProjection,VARIANT as VIEW
from plugins.vn_oneshot_po.pair import EnglishSlot,CID,VARIANT,NAMES,MEMBER,project
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.workspace import create_workspace,export_workspace,inspect_sources
from scriptneko.sdk import (CodecRef,GameAssetError,GameAssetRule,GamePackage,GameProfile,GameSource,NativeFile,
                            NativePackageContext,RasterImageCodec,SingleFileArchiveCodec,encode_rgba_png)

def source():
    return (b'#: owned\nmsgid "Hello world"\nmsgstr "Hola"\n\n'
            b'#: owned\nmsgid "@niko Secret"\nmsgstr "Oculto"\n\n'
            b'#: owned\nmsgid "Another line"\nmsgstr "Otra"\n')
def target():return b'msgid "LANGUAGE"\nmsgstr "English"\n'

class SafePOTests(unittest.TestCase):
    def setUp(self):self.enterContext(patch('socket.create_connection',side_effect=AssertionError('network forbidden')))

    def test_exact_loader_pair_boundaries_and_unsupported_grammar(self):
        self.assertEqual(len(parse(source())),3)
        for raw in (b'msgid "A"\nmsgstr "B"\nmsgid "C"\nmsgstr "D"\n',
                    b'msgid "A"\n# comment\nmsgstr "B"\n',b'msgid "A"\n"continued"\nmsgstr "B"\n',
                    b'msgid "A"\rmsgstr "B"\r',
                    b'msgid "A"\nmsgstr "B"\n\nmsgid "A"\nmsgstr "B"\n'):
            with self.subTest(raw=raw),self.assertRaises(ValueError):parse(raw)

    def test_ruby_eval_injection_and_unicode_disguises_are_rejected(self):
        for raw in (b'msgid "A"\nmsgstr "#{danger}"\n',b'msgid "A"\nmsgstr "#$global"\n',
                    b'msgid "A"\nmsgstr "#@ivar"\n',b'msgid "A"\nmsgstr "\\u0023{danger}"\n'):
            with self.subTest(raw=raw),self.assertRaises(ValueError):parse(raw)
        for value in ('#{danger}','#$global','#@ivar','back\\slash','line\nbreak','@name',
                      'bad\u202e bidi','[name]','<color>','100%','A_B'):
            with self.subTest(value=value):self.assertFalse(plain(value))
        # A quote is escaped as a string literal, never emitted as Ruby code.
        out=quote('Hello "there"');self.assertEqual(out,b'"Hello \\"there\\""');self.assertNotIn(b'#',out)
        out=quote('Hi"); run("code")')
        self.assertNotIn(b'"',out[1:-1].replace(b'\\"',b''))
        self.assertNotIn(b'#',out)
        with self.assertRaises(ValueError):parse(b'msgid "A"\nmsgstr "\\u0023 harmless"\n',require_hash_free=True)

    def test_crc_collisions_are_refused(self):
        with patch('plugins.vn_oneshot_po.po.zlib.crc32',return_value=123),self.assertRaises(ValueError):parse(source())

    def test_known_portrait_prefix_and_raw_literal_boundaries(self):
        self.assertEqual(split_source('@niko Hello'),('@niko ','Hello'))
        self.assertEqual(quote_parts('@niko ','Hello "world"'),b'"@niko Hello \\"world\\""')
        for text in ('@niko', '@niko @other Hello', '@bad-name Hello', '@'+('a'*63)+' Hello', '@niko #{bad}'):
            with self.subTest(text=text):self.assertIsNone(split_source(text))
        for prefix in ('@bad-name ', '@niko @other ', '@'+('a'*63)+' ', 'not-a-prefix'):
            with self.subTest(prefix=prefix),self.assertRaises(ValueError):quote_parts(prefix,'Hello')
        rows=parse(b'#: own\nmsgid "\\u0041"\nmsgstr "x"\n\n#: own\nmsgid "B \\"q\\""\nmsgstr "x"\n')
        self.assertFalse(next(iter(rows.values())).source_literal_safe)
        self.assertTrue(list(rows.values())[1].source_literal_safe)

    def test_generated_prefixes_round_trip_and_forbidden_suffixes_fail(self):
        rng=random.Random(420530)
        alphabet=string.ascii_letters+string.digits+'_'
        for _ in range(300):
            name=''.join(rng.choice(alphabet) for _ in range(rng.randrange(1,63)))
            prefix='@'+name+' '
            self.assertEqual(split_source(prefix+'Hello'),(prefix,'Hello'))
            self.assertEqual(quote_parts(prefix,'Hello'),('"'+prefix+'Hello"').encode())
            for suffix in ('@other','#{evil}','\\code','[bad]','\x00'):
                with self.assertRaises(ValueError):quote_parts(prefix,'Hello '+suffix)

class SafePOHostTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch('socket.create_connection',side_effect=AssertionError('network forbidden')))
        self.raw={NAMES[0]:source(),NAMES[1]:target()};self.codec=EnglishSlot();self.cfg={'variant':VARIANT};self.ctx=NativePackageContext('en','pl')
    def streams(self):return {name:BytesIO(data) for name,data in self.raw.items()}
    def outputs(self):return {name:BytesIO() for name in NAMES}

    def test_context_enforced_snapshot_aliases_and_replacement_integrity(self):
        streams=self.streams();index=self.codec.inspect(streams,self.cfg,context=self.ctx)
        with self.assertRaises(GameAssetError):self.codec.inspect(streams,self.cfg,context=NativePackageContext('ja','pl'))
        with self.assertRaises(GameAssetError):self.codec.rebuild(streams,index,{},streams,self.cfg,context=self.ctx)
        with self.assertRaises(GameAssetError):self.codec.rebuild(streams,replace(index,codec_id='foreign'),{},self.outputs(),self.cfg,context=self.ctx)
        sink=BytesIO();self.codec.read_member(streams,index,'view',sink,self.cfg,context=self.ctx)
        adapter=EnglishProjection();doc=adapter.parse(sink.getvalue(),{'variant':VIEW});self.assertEqual(len(doc.units),3)
        tampered=sink.getvalue().replace(b'Hello world',b'Swapped text')
        with self.assertRaises(GameAssetError):self.codec.rebuild(streams,index,{'view':BytesIO(tampered)},self.outputs(),self.cfg,context=self.ctx)
        streams[NAMES[0]].seek(0);streams[NAMES[0]].write(b'!')
        with self.assertRaises(GameAssetError):self.codec.read_member(streams,index,'view',BytesIO(),self.cfg,context=self.ctx)

    def test_context_mutation_and_nonempty_outputs_are_rejected(self):
        streams=self.streams();index=self.codec.inspect(streams,self.cfg,context=self.ctx)
        class ContextChangingOutput(BytesIO):
            def write(_,data):
                object.__setattr__(self.ctx,'target_locale','fr')
                return super().write(data)
        with self.assertRaises(GameAssetError):self.codec.read_member(streams,index,'view',ContextChangingOutput(),self.cfg,context=self.ctx)
        object.__setattr__(self.ctx,'target_locale','pl')
        first=BytesIO();occupied=BytesIO(b'occupied')
        with self.assertRaises(GameAssetError):
            self.codec.rebuild(streams,index,{}, {NAMES[0]:first,NAMES[1]:occupied},self.cfg,context=self.ctx)
        self.assertEqual(first.getvalue(),b'')

    def test_host_noop_and_ruby_safe_english_slot_edit(self):
        assets=GameAssetRegistry();assets.register_package_codec(self.codec);formats=FormatRegistry();adapter=EnglishProjection();formats.register(adapter)
        group=GamePackage(NAMES[0],CodecRef(CID,'1.0.0',self.cfg),
            tuple(NativeFile(name,sha256(self.raw[name]).hexdigest()) for name in NAMES),
            (GameAssetRule(MEMBER,'dialogue',CodecRef(adapter.format_id,'1.0.0',{'variant':VIEW})),))
        profile=GameProfile('owned:oneshot','1.0.0','Owned','Owned','Edition',(group,))
        with tempfile.TemporaryDirectory(prefix='owned-po-') as tmp:
            root=Path(tmp)
            with self.assertRaises(GameAssetError):inspect_sources(self.streams(),profile,assets,context=NativePackageContext('ja','pl'))
            work=create_workspace(self.streams(),profile,root/'work',assets,formats,context=self.ctx,reserve_bytes=0)
            asset,=work.manifest['assets'];self.assertEqual(asset['units'],3)
            same=export_workspace(work.root,root/'same',assets,formats,reserve_bytes=0)
            for name,data in self.raw.items():self.assertEqual((same.root/name).read_bytes(),data)
            view=(work.root/asset['document_path']).read_bytes();doc=adapter.parse(view,{'variant':VIEW})
            changed=adapter.render(doc,{doc.units[0].key:'Cześć "przyjacielu"'},{'variant':VIEW})
            edited=export_workspace(work.root,root/'edited',assets,formats,document_replacements={asset['document_path']:changed},reserve_bytes=0)
            self.assertEqual((edited.root/NAMES[0]).read_bytes(),self.raw[NAMES[0]])
            native=(edited.root/NAMES[1]).read_bytes();self.assertTrue(native.startswith(self.raw[NAMES[1]]))
            self.assertNotIn(b'#',native);self.assertEqual(len(parse(native,require_hash_free=True)),2)

    def test_portrait_prefix_is_opaque_and_preserved(self):
        streams=self.streams();index=self.codec.inspect(streams,self.cfg,context=self.ctx)
        sink=BytesIO();self.codec.read_member(streams,index,'view',sink,self.cfg,context=self.ctx)
        adapter=EnglishProjection();cfg={'variant':VIEW};doc=adapter.parse(sink.getvalue(),cfg)
        unit=next(u for u in doc.units if u.source=='Secret')
        for target_text in ('@other Bad','#{danger}','#$x','#@x','\\u0023{danger}','bad\nline'):
            with self.subTest(target=target_text),self.assertRaises(Exception):adapter.render(doc,{unit.key:target_text},cfg)
        candidate=adapter.render(doc,{unit.key:'A different line'},cfg)
        out=self.outputs();self.codec.rebuild(streams,index,{'view':BytesIO(candidate)},out,self.cfg,context=self.ctx)
        native=out[NAMES[1]].getvalue()
        self.assertIn(b'msgid "@niko Secret"\nmsgstr "@niko A different line"',native)
        altered=sink.getvalue().replace(b'@niko ',b'@nico ')
        with self.assertRaises(GameAssetError):self.codec.rebuild(streams,index,{'view':BytesIO(altered)},self.outputs(),self.cfg,context=self.ctx)

    def test_prefix_change_rejected_even_with_artificial_crc_collision(self):
        self.raw={NAMES[0]:b'#: owned\nmsgid "@niko Hello"\nmsgstr "Hola"\n',NAMES[1]:b'# owned\n'}
        with patch('zlib.crc32',return_value=1):
            streams=self.streams();index=self.codec.inspect(streams,self.cfg,context=self.ctx)
            sink=BytesIO();self.codec.read_member(streams,index,'view',sink,self.cfg,context=self.ctx)
            altered=sink.getvalue().replace(b'@niko ',b'@nico ')
            EnglishProjection().parse(altered,{'variant':VIEW})  # CRC alone cannot prove the prefix.
            with self.assertRaises(GameAssetError):self.codec.rebuild(streams,index,{'view':BytesIO(altered)},self.outputs(),self.cfg,context=self.ctx)

    def test_json_ruby_escape_difference_never_becomes_editable(self):
        adapter=EnglishProjection();cfg={'variant':VIEW}
        escaped_source=b'#: owned\nmsgid "\\u0041"\nmsgstr "A"\n'
        self.assertEqual(len(adapter.parse(project(escaped_source,b'# owned\n'),cfg).units),0)
        normal_source=b'#: owned\nmsgid "A"\nmsgstr "A"\n'
        escaped_existing=b'msgid "\\u0041"\nmsgstr "B"\n'
        self.assertEqual(len(adapter.parse(project(normal_source,escaped_existing),cfg).units),0)

    def test_combined_owned_dialogue_png_and_bmp_native_export(self):
        assets=GameAssetRegistry();assets.register_package_codec(self.codec)
        assets.register_archive_codec(SingleFileArchiveCodec('resource_loose_raster:single-file'))
        assets.register_image_codec(RasterImageCodec('resource_loose_raster:raster'))
        formats=FormatRegistry();adapter=EnglishProjection();formats.register(adapter)
        group=GamePackage(NAMES[0],CodecRef(CID,'1.0.0',self.cfg),
            tuple(NativeFile(name,sha256(self.raw[name]).hexdigest()) for name in NAMES),
            (GameAssetRule(MEMBER,'dialogue',CodecRef(adapter.format_id,'1.0.0',{'variant':VIEW})),))
        png=encode_rgba_png(2,2,b'\x10\x20\x30\xff'*4);buf=BytesIO()
        with Image.new('RGB',(2,2),(16,32,48)) as image:image.save(buf,format='BMP')
        raw=self.raw|{'Graphics/owned.png':png,'Graphics/owned.bmp':buf.getvalue()};sources=[group]
        for name,kind in (('Graphics/owned.png','png'),('Graphics/owned.bmp','bmp')):
            sources.append(GameSource(name,CodecRef('resource_loose_raster:single-file','1.0.0',{'member_name':name}),
                (GameAssetRule(name,'image',CodecRef('resource_loose_raster:raster','1.0.0',{'format':kind})),),sha256(raw[name]).hexdigest()))
        profile=GameProfile('owned:oneshot-mixed','1.0.0','Owned','Owned','Edition',tuple(sources))
        with tempfile.TemporaryDirectory(prefix='owned-mixed-po-') as tmp:
            root=Path(tmp);work=create_workspace({n:BytesIO(v) for n,v in raw.items()},profile,root/'work',assets,formats,context=self.ctx,reserve_bytes=0)
            docs=[x for x in work.manifest['assets'] if x['kind']=='dialogue'];images=[x for x in work.manifest['assets'] if x['kind']=='image']
            self.assertEqual((len(docs),len(images)),(1,2))
            same=export_workspace(work.root,root/'same',assets,formats,reserve_bytes=0)
            for name,data in raw.items():self.assertEqual((same.root/name).read_bytes(),data)
            doc=adapter.parse((work.root/docs[0]['document_path']).read_bytes(),{'variant':VIEW})
            changed=adapter.render(doc,{doc.units[0].key:'Owned translation'},{'variant':VIEW})
            pixels=encode_rgba_png(2,2,b'\x11\x20\x30\xff'+b'\x10\x20\x30\xff'*3)
            out=export_workspace(work.root,root/'edited',assets,formats,document_replacements={docs[0]['document_path']:changed},
                image_replacements={item['frames'][0]['image_path']:pixels for item in images},reserve_bytes=0)
            self.assertEqual((out.root/NAMES[0]).read_bytes(),raw[NAMES[0]])
            self.assertTrue((out.root/NAMES[1]).read_bytes().startswith(raw[NAMES[1]]))
            self.assertNotEqual((out.root/'Graphics/owned.png').read_bytes(),png)
            self.assertNotEqual((out.root/'Graphics/owned.bmp').read_bytes(),raw['Graphics/owned.bmp'])

if __name__=='__main__':unittest.main()
