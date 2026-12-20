"""Cancellation and integrity remain safe for old and optional new adapters."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import time
import unittest

from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import workspace
from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.sdk import CodecRef, Document, GameAssetRule, GameProfile, GameSource, NativePackageContext, Unit
from tests.test_gierki_renpy_graphics_profiles import archive, providers, RPA_CONFIG


class Token:
    def __init__(self):
        self.stop = threading.Event()

    def check(self):
        if self.stop.is_set():
            raise GameAssetError('cancelled', 'cancelled')


class Adapter:
    api_version = 1
    format_id = 'vn_renpy_container:rpyc-large-isolated'
    version = '1.0.0'

    def __init__(self):
        self.received = []
        self.started = threading.Event()
        self.block = False

    def validate_config(self, config):
        pass

    def parse(self, raw, config):
        return Document(self.format_id, raw, (Unit('a', raw.split(b'|')[0].decode()),), None)

    def render(self, document, translations, config):
        return translations.get('a', document.units[0].source).encode() + b'|' + document.raw.split(b'|', 1)[1]

    def parse_with_cancellation(self, raw, config, cancel):
        self.received.append(('parse', cancel))
        self.started.set()
        while self.block:
            cancel.check()
            time.sleep(.02)
        cancel.check()
        return self.parse(raw, config)

    def render_with_cancellation(self, document, translations, config, cancel):
        self.received.append(('render', cancel))
        cancel.check()
        return self.render(document, translations, config)


def project(adapter):
    native = archive([('scene.rpyc', b'hello|ORIGINAL')])
    source = GameSource('game/script.rpa', CodecRef('vn_renpy_container:rpa3-py2', '1.0.0', RPA_CONFIG),
                        (GameAssetRule('scene.rpyc', 'dialogue', CodecRef(adapter.format_id, '1.0.0', {})),),
                        sha256(native).hexdigest())
    profile = GameProfile('fixture:cancellable', '1.0.0', 'Owned', 'Synthetic', 'Test', (source,))
    assets, _ = providers()
    formats = FormatRegistry()
    formats.register(adapter)
    return native, source, profile, assets, formats


class CancellableHostTests(unittest.TestCase):
    def test_legacy_adapter_and_optional_token(self):
        class Legacy:
            api_version = 1
            format_id = 'legacy'
            version = '1.0.0'
            def parse(self, raw, config):
                return Document('legacy', raw, (Unit('a', 'text'),), None)
            def render(self, document, translations, config):
                return b'written'
        formats, token = FormatRegistry(), Token()
        formats.register(Legacy())
        document = formats.parse('legacy', b'data', {})
        self.assertEqual(formats.render(document, {'a': 'new'}, {}), b'written')
        document = formats.parse_cancellable('legacy', b'data', {}, token)
        self.assertEqual(formats.render_cancellable(document, {'a': 'new'}, {}, token), b'written')

    def test_cancel_reaches_running_parse_and_does_not_publish(self):
        adapter, token, errors = Adapter(), Token(), []
        adapter.block = True
        native, source, profile, assets, formats = project(adapter)
        with TemporaryDirectory() as temp:
            dest = Path(temp) / 'work'
            def run():
                try:
                    workspace.create_workspace({source.name: BytesIO(native)}, profile, dest, assets, formats,
                                               context=NativePackageContext('en', 'pl'), cancel=token, reserve_bytes=0)
                except Exception as error:
                    errors.append(error)
            thread = threading.Thread(target=run)
            thread.start()
            self.assertTrue(adapter.started.wait(5))
            token.stop.set()
            thread.join(5)
            self.assertFalse(thread.is_alive())
            self.assertEqual([error.code for error in errors], ['cancelled'])
            self.assertFalse(dest.exists())

    def test_original_based_render_refuses_opaque_mutation(self):
        adapter, token = Adapter(), Token()
        native, source, profile, assets, formats = project(adapter)
        with TemporaryDirectory() as temp:
            root = Path(temp)
            work = workspace.create_workspace({source.name: BytesIO(native)}, profile, root / 'work', assets, formats,
                                              context=NativePackageContext('en', 'pl'), cancel=token, reserve_bytes=0)
            path = work.manifest['assets'][0]['document_path']
            with self.assertRaises(GameAssetError) as error:
                workspace.export_workspace(work.root, root / 'bad', assets, formats,
                                           document_replacements={path: b'world|MUTATED'}, cancel=token, reserve_bytes=0)
            self.assertEqual(error.exception.code, 'document_integrity')
            out = workspace.export_workspace(work.root, root / 'good', assets, formats,
                                             document_replacements={path: b'world|ORIGINAL'}, cancel=token, reserve_bytes=0)
            self.assertTrue((out.root / source.name).exists())
            self.assertTrue(any(kind == 'render' and bridge.source is token for kind, bridge in adapter.received))
