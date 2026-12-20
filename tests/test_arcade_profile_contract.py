"""Owned self-referential Say and raster fixture through the real data recipe."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from contextlib import ExitStack
from unittest.mock import patch
import json,unittest
from tests.profile_paths import plugin_path
from plugins.vn_renpy_container.compiled import CompiledRpycLiterals
from plugins.vn_renpy_container.plugin import setup
from plugins.vn_renpy_container.loader_package import LOADERS
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.game_assets.workspace import create_workspace,export_workspace
from scriptneko.sdk import NativePackageContext,PluginContext,encode_rgba_png,decode_png_rgba
from tests.test_rewrite_rpyc import fixture,say,text
from tests.test_rewrite_renpy_container import fixture as archive

ROOT=Path(__file__).resolve().parents[1]
VARIANT='rpyc-7.3.5.606-unlocked-literals-menu-start-say-v4'


class ArcadeProfileContract(unittest.TestCase):
    def test_complete_metadata_dialect_native_speaker_and_image_roundtrip(self):
        folder=plugin_path(ROOT / 'plugins', 'profile_arcade_spirits_localization')
        profiles=read_profile_bundle(folder,json.loads((folder/'plugin.json').read_bytes()))
        profile,=(item for item in profiles if item.profile_id.endswith(':windows-exact-v1'))
        self.assertEqual(profile.version,'1.4.0')
        source=next(s for s in profile.sources if any(r.kind=='dialogue' for r in s.rules))
        rule=source.rules[0]
        self.assertEqual(len(source.rules),108)
        self.assertEqual(rule.codec.config['variant'],VARIANT)
        self.assertEqual(len(rule.codec.config['names']),30)
        native=fixture([say(text('Owned [person] line'),who='fixture_actor',memo=b'q\x01',tail=[('statement_start',b'h\x01')])],variant=VARIANT)
        png=encode_rgba_png(2,2,b'\x10\x20\x30\xff'*4)
        originals={s.name:archive([(rule.pattern,native),('opaque.bin',b'owned opaque')]) if s.name==source.name else archive([('owned.png',png),('opaque.bin',b'owned opaque')]) for s in profile.sources}
        loaders={name:b'Owned inert loader '+str(i).encode() for i,name in enumerate(LOADERS)}
        originals.update(loaders)
        self.enterContext(patch('plugins.vn_renpy_container.loader_package.LOADERS',{name:sha256(raw).hexdigest() for name,raw in loaders.items()}))
        profile=replace(profile,sources=tuple(replace(s,files=tuple(replace(f,sha256=sha256(originals[f.name]).hexdigest()) for f in s.files)) if hasattr(s,'files') else replace(s,sha256=sha256(originals[s.name]).hexdigest()) for s in profile.sources))
        ctx=PluginContext('vn_renpy_container');setup(ctx);assets,formats=GameAssetRegistry(),FormatRegistry()
        for codec in ctx.archive_codecs.values():assets.register_archive_codec(codec)
        for codec in ctx.package_codecs.values():assets.register_package_codec(codec)
        for codec in ctx.image_codecs.values():assets.register_image_codec(codec)
        for codec in ctx.formats.values():formats.register(codec)
        with TemporaryDirectory() as temporary:
            root=Path(temporary);work=create_workspace({n:BytesIO(b) for n,b in originals.items()},profile,root/'work',assets,formats,context=NativePackageContext('en','pl'),import_kinds=['dialogue','image'],reserve_bytes=0)
            unchanged=export_workspace(work.root,root/'noop',assets,formats,reserve_bytes=0)
            for name,body in originals.items():self.assertEqual((unchanged.root/name).read_bytes(),body)
            dialogue=next(a for a in work.manifest['assets'] if a['kind']=='dialogue');image=next(a for a in work.manifest['assets'] if a['kind']=='image')
            doc=formats.parse(rule.codec.codec_id,native,rule.codec.config)
            self.assertEqual(len(doc.units),1)
            self.assertEqual(doc.units[0].speaker,'fixture_actor')
            changed=formats.render(doc,{doc.units[0].key:'Owned changed [person] line'},rule.codec.config)
            pixels=b'\x11\x20\x30\xff'+b'\x10\x20\x30\xff'*3
            output=export_workspace(work.root,root/'changed',assets,formats,document_replacements={dialogue['document_path']:changed},image_replacements={image['frames'][0]['image_path']:encode_rgba_png(2,2,pixels)},reserve_bytes=0)
            for source in profile.sources:
                package=hasattr(source,'files')
                codec=(assets.get_package_codec if package else assets.get_archive_codec)(source.archive.codec_id,source.archive.version)
                with ExitStack() as stack:
                    stream={f.name:stack.enter_context((output.root/f.name).open('rb')) for f in source.files} if package else stack.enter_context((output.root/source.name).open('rb'))
                    kwargs={'context':NativePackageContext('en','pl')} if package else {}
                    index=codec.inspect(stream,source.archive.config,**kwargs)
                    for member in index.members:
                        raw=BytesIO();codec.read_member(stream,index,member.key,raw,source.archive.config,**kwargs)
                        if member.name==rule.pattern:
                            fresh=CompiledRpycLiterals().parse(raw.getvalue(),{'variant':VARIANT})
                            self.assertEqual((fresh.units[0].source,fresh.units[0].speaker),('Owned changed [person] line','fixture_actor'))
                        elif member.name=='owned.png':self.assertEqual(decode_png_rgba(raw.getvalue())[2],pixels)
                        else:self.assertEqual(raw.getvalue(),b'owned opaque')
