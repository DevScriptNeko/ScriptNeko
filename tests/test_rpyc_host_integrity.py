"""Synthetic host regression: editable dialogue cannot alter hidden RPYC data."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import zlib

from plugins.vn_renpy_container import compiled as C, compiled_editable as E
from plugins.vn_renpy_container.archive import RPA3Python2ArchiveCodec, PY2_VARIANT
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.workspace import create_workspace, export_workspace
from scriptneko.sdk import CodecRef, GameSource, GameProfile, GameAssetRule, NativePackageContext, GameAssetError
from tests import test_rewrite_rpyc as F
from tests.test_rewrite_renpy_container import fixture


def document(variant, *, hidden='Original hidden data', who='a', status='original'):
    if variant == C.FRAMED_VARIANT:
        # Protocol 5 needs FRAME and STACK_GLOBAL, including in negative tests.
        from tests.test_renpy_framed85 import frame, word, say
        import struct

        def node(kind, fields):
            head = word('renpy.ast') + word(kind) + b'\x93)\x81N}('
            return head + b''.join(word(k) + word(v) for k, v in fields) + b'u\x86b'

        meta = b'}(' + word('version') + b'J' + struct.pack('<i', 5003000) + word('key') + word('unlocked') + b'u'
        first = node('Say', [('who', who), ('what', 'Owned speech'), ('status', status)])
        opaque = node('Python', [('code', hidden)])
        payload = b'\x80\x05' + frame(meta + b'](' + first) + frame(opaque + say('Another speech') + b'e\x86.')
        return F.fixture([], variant=variant, inner=payload)
    rows = [F.say(F.text('Owned speech'), who=who, tail=[('status', F.text(status))]),
            F.record('Python', [('code', F.text(hidden))]),
            F.say(F.text('Another speech'), who='b')]
    if variant in C.LEGACY_VARIANTS:
        return zlib.compress(F.payload(rows)) + F.TRAILER
    return F.fixture(rows, variant=variant)


class RpycHostIntegrity(unittest.TestCase):
    def exercise(self, variant, mode, editable_only=True):
        with TemporaryDirectory(prefix='rpyc-integrity-') as temp:
            root = Path(temp)
            cfg, acfg = {'variant': variant}, {'variant': PY2_VARIANT}
            raw = document(variant)
            archive = fixture([('prologue.rpyc', raw), ('other.bin', b'untouched')])
            codec = E.EditableCompiledRpycLiterals() if editable_only else C.CompiledRpycLiterals()
            baseline = codec.parse(raw, cfg)
            key = baseline.units[0].key
            profile = GameProfile('owned:integrity', '1.0.0', 'Owned', 'Synthetic', 'Synthetic', (
                GameSource('game/archive.rpa', CodecRef('vn_renpy_container:rpa3-py2', '1.0.0', acfg),
                    (GameAssetRule('prologue.rpyc', 'dialogue', CodecRef(codec.format_id, '1.0.0', cfg)),),
                    sha256(archive).hexdigest()),))
            assets, formats = GameAssetRegistry(), FormatRegistry()
            assets.register_archive_codec(RPA3Python2ArchiveCodec())
            formats.register(codec)
            workspace = create_workspace({'game/archive.rpa': BytesIO(archive)}, profile, root / 'workspace',
                assets, formats, context=NativePackageContext('en', 'pl'), import_kinds=['dialogue'], reserve_bytes=0)
            path = workspace.manifest['assets'][0]['document_path']
            empty = {}
            if mode == 'edit':
                replacement = codec.render(baseline, {key: 'Edited 日本語'}, cfg)
            elif mode in ('empty', 'missing_witness'):
                replacement = codec.render(baseline, {key: ''}, cfg)
                if mode == 'empty': empty = {path: [key]}
            elif mode == 'whitespace':
                replacement = codec.render(baseline, {key: ' '}, cfg)
                empty = {path: [key]}
            elif mode == 'hidden':
                replacement = document(variant, hidden='Altered hidden data')
            elif mode == 'speaker':
                replacement = document(variant, who='z')
            elif mode == 'status':
                replacement = document(variant, status='changed')
            else:
                replacement = raw
            kwargs = dict(document_replacements={path: replacement}, empty_unit_keys=empty, reserve_bytes=0)
            if mode in ('hidden', 'whitespace', 'status'):
                with self.assertRaises(GameAssetError) as caught:
                    export_workspace(workspace.root, root / 'export', assets, formats, **kwargs)
                self.assertEqual(caught.exception.code, 'document_integrity')
                return
            if mode in ('speaker', 'missing_witness'):
                with self.assertRaises(GameAssetError) as caught:
                    export_workspace(workspace.root, root / 'export', assets, formats, **kwargs)
                self.assertEqual(caught.exception.code, 'document_identity')
                return
            result = export_workspace(workspace.root, root / 'export', assets, formats, **kwargs)
            out = BytesIO((result.root / 'game/archive.rpa').read_bytes())
            ix = assets.inspect('vn_renpy_container:rpa3-py2', out, acfg, version='1.0.0')
            stream = BytesIO()
            assets.read_member('vn_renpy_container:rpa3-py2', out, ix, 'member-000000', stream, acfg, version='1.0.0')
            self.assertEqual(stream.getvalue(), replacement)
            stream = BytesIO()
            assets.read_member('vn_renpy_container:rpa3-py2', out, ix, 'member-000001', stream, acfg, version='1.0.0')
            self.assertEqual(stream.getvalue(), b'untouched')

    def test_all_variants_edit_noop_empty_and_protection(self):
        variants = C.ADDED_VARIANTS | {C.LEGACY_VARIANT, C.RPC2_VARIANT}
        for variant in sorted(variants):
            for editable_only in (True, False):
                for mode in ('noop', 'edit', 'empty', 'hidden', 'speaker', 'status', 'missing_witness', 'whitespace'):
                    with self.subTest(variant=variant, editable_only=editable_only, mode=mode):
                        self.exercise(variant, mode, editable_only)


if __name__ == '__main__':
    unittest.main()
