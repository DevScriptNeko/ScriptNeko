from struct import pack, unpack_from
from unittest import TestCase

from plugins.vn_mgscript.compiled import MGScriptCompiled, VARIANT, literal
from scriptneko.sdk import FormatError


class NativeMGScriptTests(TestCase):
    def test_growth_updates_label_line_and_branch_offsets(self):
        cfg = {'variant': VARIANT, 'contract': '410890', 'language': 'en'}
        dialogue = (
            pack('<HHH', 2, 16, 1) + pack('<H', 3) + literal('JP literal')
            + pack('<H', 3) + literal('Test Speaker') + pack('<H', 3) + literal('Old')
            + pack('<HI', 2, 0)
        )
        end = 6 + len(dialogue)
        body = pack('<HI', 6, end) + dialogue + pack('<H', 0)
        raw = b'MGSC' + pack('<IIII', 1, 1, 1, len(body)) + literal('main') + pack('<II', end, end) + body
        codec = MGScriptCompiled()
        doc = codec.parse(raw, cfg)
        unit, = doc.units
        self.assertEqual(unit.speaker, 'Test Speaker')
        self.assertEqual(codec.render(doc, {}, cfg), raw)
        target = 'Longer UTF-8 ę'
        modified = codec.render(doc, {unit.key: target}, cfg)
        fresh = codec.parse(modified, cfg)
        self.assertEqual((fresh.units[0].source, fresh.units[0].speaker), (target, unit.speaker))
        delta = len(literal(target)) - len(literal('Old'))
        self.assertEqual(tuple(position for _, position in fresh.state.pointers), (end + delta,) * 3)
        self.assertEqual(unpack_from('<I', modified, 16)[0], len(body) + delta)

    def test_hou_logic_operations_are_limited_to_the_qualified_contract(self):
        codec = MGScriptCompiled()
        for operation in (11, 12):
            body = (pack('<HHH', 3, 8, operation) + pack('<Hi', 2, 1)
                    + pack('<Hi', 2, 2) + pack('<I', 22) + pack('<H', 0))
            raw = b'MGSC' + pack('<IIII', 1, 1, 0, len(body)) + literal('main') + pack('<I', 0) + body
            config = {'variant': VARIANT, 'contract': '2491040', 'language': 'en'}
            document = codec.parse(raw, config)
            self.assertEqual(codec.render(document, {}, config), raw)
            with self.assertRaises(FormatError):
                codec.parse(raw, dict(config, contract='410890'))
        unsupported = body[:4] + pack('<H', 13) + body[6:]
        bad = raw[:-len(body)] + unsupported
        with self.assertRaises(FormatError):
            codec.parse(bad, config)
