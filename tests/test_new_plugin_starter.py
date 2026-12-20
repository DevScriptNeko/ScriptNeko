"""Community starter smoke and contract gate; generated owned inputs only."""
from dataclasses import replace
from io import BytesIO
from pathlib import Path
import tempfile
import unittest

from PIL import Image
from plugin_manager import PluginManager
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.workspace import profile_capabilities
from scriptneko.sdk import FormatError
from scriptneko.sdk.testing import exercise

ROOT = Path(__file__).resolve().parents[1]


class StarterTests(unittest.TestCase):
    def manager(self, enabled):
        temporary = self.enterContext(tempfile.TemporaryDirectory(prefix='sn-starter-'))
        manager = PluginManager(ROOT / 'examples/game_plugins',
            config_getter=lambda: {'PLUGINS': {identity: {'enabled': True} for identity in enabled}},
            data_root=Path(temporary) / 'plugin_data')
        self.addCleanup(manager.shutdown)
        self.assertFalse(manager.discovery_errors)
        return manager

    def test_synthetic_author_harness_for_every_registered_codec(self):
        context = self.manager(('vn_synthetic_engine',)).load('vn_synthetic_engine')
        source = b'SNDEMO1\nOwned synthetic message\n'
        before, after = BytesIO(), BytesIO()
        Image.new('RGBA', (2, 3), (10, 20, 30, 40)).save(before, 'PNG')
        Image.new('RGBA', (2, 3), (50, 60, 70, 80)).save(after, 'PNG')
        frame = context.image_codecs['vn_synthetic_engine:raster'].decode(before.getvalue(), {'format': 'png'}).frames[0].frame_id
        member = context.archive_codecs['vn_synthetic_engine:loose'].inspect(BytesIO(source), {'member_name': 'own.sndemo'}).members[0].key
        for text in ('', 'x', 'long ' * 1000, 'żółć 日本語\n\t"\\'):
            outputs = exercise(context,
                formats=[('vn_synthetic_engine:text', source, {'variant': 'owned-envelope-v1'}, {'message': text})],
                archives=[('vn_synthetic_engine:loose', source, {'member_name': 'own.sndemo'}, {member: b'owned replacement'})],
                images=[('vn_synthetic_engine:raster', before.getvalue(), {'format': 'png'}, {frame: after.getvalue()})])
            self.assertEqual(outputs[0], b'SNDEMO1\n' + text.encode())

    def test_parser_and_writer_reject_malformed_unknown_and_forged_state(self):
        context = self.manager(('vn_synthetic_engine',)).load('vn_synthetic_engine')
        codec = context.formats['vn_synthetic_engine:text']
        config = {'variant': 'owned-envelope-v1'}
        for raw in (b'', b'OTHER\ntext', b'SNDEMO1\n\xff'):
            with self.assertRaises(FormatError):
                codec.parse(raw, config)
        document = codec.parse(b'SNDEMO1\nfixture', config)
        for value in ({'other': 'x'}, {'message': '\ud800'}, {'message': 3}):
            with self.assertRaises(FormatError):
                codec.render(document, value, config)
        with self.assertRaises(FormatError):
            codec.render(replace(document, units=()), {}, config)
        with self.assertRaises(FormatError):
            codec.parse(document.raw, {'variant': 'guess'})
        self.assertEqual(codec.render(document, {}, config), document.raw)

    def test_data_profile_has_no_executable_entry_and_needs_pinned_engine(self):
        for enabled, expected in ((('profile_synthetic_game',), False),
                (('profile_synthetic_game', 'vn_synthetic_engine'), True)):
            manager = self.manager(enabled)
            assets, formats = GameAssetRegistry(), FormatRegistry()
            manager.register_formats(formats)
            manager.register_game_assets(assets)
            record = manager.records['profile_synthetic_game']
            self.assertIsNone(record['state'])
            self.assertFalse((record['path'] / 'plugin.py').exists())
            result = profile_capabilities(assets.get_profile('profile_synthetic_game:demo'), assets, formats)
            self.assertEqual(result['read'], expected)
            self.assertEqual(result['write'], expected)


if __name__ == '__main__':
    unittest.main()
