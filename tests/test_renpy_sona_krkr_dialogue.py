"""Owned RPYC records exercising the exact custom Sona text projection."""

from dataclasses import replace
import json
import struct
import unittest

from plugins.vn_renpy_container import sona_krkr_dialogue as S
from scriptneko.sdk import FormatError
from tests import test_rewrite_rpyc as F

CONFIG = {'variant': S.VARIANT}


def statement(text=None, *, alternate=None, memo=b''):
    token = lambda name: F.text('_krkr') + F.text(name) + b'\x86'
    if text is None:
        parsed = token('newline') + b'N' + b'\x86'
        line = '_krkr newline'
    else:
        encoded = json.dumps(text, ensure_ascii=False)
        arguments = (b'(' + F.text(encoded) + F.text('own.rpy')
                     + b'J' + struct.pack('<i', 8) + b'J' + struct.pack('<i', 0) + b't')
        expr = F.record('PyExpr', []).replace(b')\x81', arguments + b'\x81', 1)
        parsed = token('text') + expr + b'\x86'
        line = '_krkr text ' + (alternate if alternate is not None else encoded)
    values = [('code_block', b'N'), ('rollback', b'N'), ('name', b'N'), ('translatable', b'\x89'),
              ('filename', F.text('own.rpy')), ('translation_relevant', b'\x89'),
              ('linenumber', b'J\x08\x00\x00\x00'), ('line', F.text(line)), ('next', b'N'),
              ('parsed', parsed), ('block', b'N'), ('subparses', b'N')]
    return F.record('UserStatement', values, memo)


def fixture(block, extra=(), **kwargs):
    return F.fixture([F.record('Label', [('block', F.sequence(block))]), *extra],
                     variant=S.FRAME, **kwargs)


class SonaDialogueTests(unittest.TestCase):
    def setUp(self):
        self.codec = S.SonaKrkrDialogue()

    def test_named_literal_edit_and_both_redundant_fields(self):
        raw = fixture([statement('【Owned speaker】'), statement(), statement('Owned "speech"'),
                       statement(), statement('Owned narration')])
        parsed = self.codec.parse(raw, CONFIG)
        first, second = parsed.units
        self.assertEqual((first.source, first.speaker), ('Owned "speech"', 'Owned speaker'))
        self.assertIsNone(second.speaker)
        self.assertEqual(self.codec.render(parsed, {}, CONFIG), raw)
        edited = self.codec.render(parsed, {first.key: 'Owned śpeech "quoted"'}, CONFIG)
        self.assertEqual(self.codec.parse(edited, CONFIG).units,
                         (replace(first, source='Owned śpeech "quoted"'), second))
        before, after = S._frame(raw, S.FRAME), S._frame(edited, S.FRAME)
        self.assertEqual((after.inactive, after.trailer), (before.inactive, before.trailer))
        quoted = json.dumps('Owned śpeech "quoted"', ensure_ascii=False)
        pairs = sorted(zip((parsed.state[0].expression, parsed.state[0].source_line),
                           (quoted, '_krkr text ' + quoted)))
        expected = before.payload
        for (lo, hi), value in reversed(pairs):
            expected = expected[:lo] + F.text(value) + expected[hi:]
        self.assertEqual(after.payload, expected)

    def test_opaque_alias_unmatched_fields_and_unqualified_control_are_skipped(self):
        block = [statement('Owned shared', memo=b'q\x01'), statement('Owned mismatched', alternate='"changed"'),
                 statement('Owned [token]'), statement('Owned untouched')]
        opaque = F.record('Python', [('code', b'h\x01')])
        parsed = self.codec.parse(fixture(block, extra=[opaque]), CONFIG)
        self.assertEqual([u.source for u in parsed.units], ['Owned untouched'])

    def test_speaker_cannot_cross_nonqualified_commands_or_label_blocks(self):
        block = [statement('【Owned speaker】'), F.record('Python', []),
                 statement(), statement('Owned unassociated')]
        parsed = self.codec.parse(fixture(block), CONFIG)
        self.assertIsNone(parsed.units[0].speaker)
        with self.assertRaises(FormatError):
            self.codec.render(parsed, {parsed.units[0].key: 'Owned [new control]'}, CONFIG)
        with self.assertRaises(FormatError):
            self.codec.parse(fixture([statement('Owned')], key='locked'), CONFIG)

    def test_opt_in_preserves_carets_at_the_same_text_boundaries(self):
        raw = fixture([statement('【Owned speaker】'), statement(), statement('^Owned^speech'),
                       statement('Unknown <shape^value'), statement('Owned plain')])
        old = self.codec.parse(raw, CONFIG)
        self.assertEqual([u.source for u in old.units], ['Owned plain'])
        config = {'variant': S.CARET_VARIANT}
        doc = self.codec.parse(raw, config)
        self.assertEqual([u.source for u in doc.units], ['^Owned^speech', 'Owned plain'])
        self.assertEqual(doc.units[0].speaker, 'Owned speaker')
        for target in ('Changed^speech', '^Changed speech', '^Changed^speech^', '^Changed^^speech'):
            with self.subTest(target=target), self.assertRaises(FormatError):
                self.codec.render(doc, {doc.units[0].key: target}, config)
        out = self.codec.render(doc, {doc.units[0].key: '^Edited^speech'}, config)
        self.assertEqual(self.codec.parse(out, config).units[0].source, '^Edited^speech')
