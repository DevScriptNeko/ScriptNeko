"""Owned symbolic screen fixture for Analogue's legacy UI byte edits."""
from dataclasses import replace
import re
import unittest
from unittest.mock import patch
import zlib

from plugins.vn_renpy_container.analogue_legacy_ui import (
    AnalogueLegacyUiText, Cancellation, VARIANT, scan, signature,
)
from scriptneko.sdk import FormatError
from tests.renpy_fixtures import Object, Raw, wire_value


CFG = {'variant': VARIANT}
TRAILER = bytes(range(16))


def constructor(module, name, state, *, reduce=False):
    symbol = b'c' + module.encode('ascii') + b'\n' + name.encode('ascii') + b'\n'
    return Raw(symbol + (b')R' if reduce else b')\x81') + wire_value(state) + b'b')


def ast(name, **state):
    return constructor('_ast', name, {key.encode('ascii'): value for key, value in state.items()}, reduce=True)


def fixture(*, text=b'Owned label {i}here{/i}', title='screen', reuse_string=False):
    name = ast('Name', id=b'ui')
    label = ast('Str', s=text)
    copies = Raw(label.encoded + b'q\x14h\x14') if reuse_string else label
    direct = ast('Call', func=ast('Attribute', attr=b'text', value=name), args=[copies])
    # Concrete py2 Str + dynamic expression is an unselected UI operand.
    dynamic = ast('Call', func=ast('Attribute', attr=b'text', value=name), args=[
        ast('BinOp', left=ast('Str', s=b'Owned prefix'), right=ast('Name', id=b'value'), op=ast('Add'))])
    code = Object('PyCode', (1, ast('Module', body=[direct, dynamic]), ('fixture.rpy', 1, 0), b'exec'))
    screen = constructor('renpy.screenlang', 'ScreenLangScreen', {b'name': title, b'code': code})
    root = ({b'version': 5003000, b'key': b'unlocked'}, [{b'type': b'fixture', b'screen': screen}])
    return zlib.compress(b'\x80\x02' + wire_value(root) + b'.') + TRAILER


class AnalogueLegacyUiTests(unittest.TestCase):
    def setUp(self):
        self.adapter = AnalogueLegacyUiText()
        self.raw = fixture()
        payload, trailer, spans, screens = scan(self.raw, Cancellation())
        self.assertEqual((screens, len(spans)), (1, 1))
        self.enterContext(patch.dict('plugins.vn_renpy_container.analogue_legacy_ui.SIGNATURES', {
            signature(payload, trailer, spans): (screens, len(spans)),
        }, clear=True))

    def test_nonascii_target_uses_unicode_and_retains_native_other_literals(self):
        original = self.adapter.parse(self.raw, CFG)
        self.assertEqual(self.adapter.render(original, {}, CFG), self.raw)
        self.assertEqual(original.units[0].key, 'screen-screen-1')
        target = 'Nowa {i}żółć{/i}'
        changed = self.adapter.render(original, {'screen-screen-1': target}, CFG)
        native = zlib.decompress(changed)
        self.assertRegex(native, re.compile(rb'X....Nowa ', re.DOTALL))
        self.assertIn(b'Owned prefix', native)
        self.assertEqual(changed[-16:], TRAILER)
        self.assertEqual(self.adapter.parse(changed, CFG).units[0].source, target)

    def test_rejects_foreign_layout_shared_target_unknown_key_and_changed_controls(self):
        document = self.adapter.parse(self.raw, CFG)
        for foreign in (fixture(title='other'), fixture(reuse_string=True), self.raw[:-1] + b'?'):
            with self.assertRaises(FormatError):
                self.adapter.parse(foreign, CFG)
        for targets in ({'screen-screen-2': 'Dynamic'}, {'screen-screen-1': 'Dropped tags'},
                        {'screen-screen-1': 'Invalid \ud800 control'}):
            with self.assertRaises(FormatError):
                self.adapter.render(document, targets, CFG)
        modified = replace(document, units=(replace(document.units[0], speaker='Fake'),))
        with self.assertRaises(FormatError):
            self.adapter.render(modified, {}, CFG)


if __name__ == '__main__':
    unittest.main()
