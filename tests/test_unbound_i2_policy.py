"""Synthetic I2 data only; no game assets."""
from dataclasses import replace
import struct
import unittest
from plugins.vn_unity_container.unbound_i2_policy import Invalid, parse, render


def num(value): return struct.pack('<i', value)
def string(value):
    raw = value.encode('utf8')
    return num(len(raw)) + raw + b'\0' * (-len(raw) % 4)
def strings(values): return num(len(values)) + b''.join(string(v) for v in values)
def boolean(value): return bytes([bool(value)]) + b'\0'*3
def fixture(locale='en'):
    data = bytearray(bytes(range(28)) + string('owned') + boolean(0) + boolean(1) + boolean(0))
    values = [('one', 'Hello', 'Witaj'), ('two', '[wait] ignored', 'Drugi'), ('three', 'World', 'Świat')]
    data += num(len(values))
    for name, english, polish in values:
        data += string(name) + num(0) + string('') + strings([english, polish])
        data += num(2) + b'\0\0\0\0' + num(0) + strings([])
    data += boolean(0) + num(0) + string('') + num(2)
    for name, code in [('English',locale), ('Polish','pl')]:
        data += string(name) + string(code) + b'\0\0\0\0'
    data += boolean(0) + num(0) + string('')*4 + num(0)*3 + num(0) + num(150) + num(50)
    return bytes(data)


class I2Tests(unittest.TestCase):
    def test_noop_edit_and_preserve_other_slots(self):
        original = fixture(); doc = parse(original)
        self.assertEqual(doc.en_slot, 0)
        self.assertEqual([x.editable for x in doc.terms], [True, False, True])
        self.assertEqual(render(doc, {}), original)
        edited = render(doc, {'term-000000': 'Another translation'})
        self.assertEqual(parse(edited).terms[0].text, 'Another translation')
        self.assertEqual([t.text for t in parse(edited).terms[1:]], [t.text for t in doc.terms[1:]])
        self.assertIn('Witaj'.encode('utf8'), edited)
        self.assertIn('Świat'.encode('utf8'), edited)

    def test_spoken_description_preserves_character_name(self):
        raw = fixture().replace(
            string('one') + num(0) + string(''),
            string('Scene/SAY.Chapter1.4') + num(0) + string('Avery (AsftuCharacterName)'),
            1,
        )
        document = parse(raw)
        self.assertEqual([term.speaker for term in document.terms], ['Avery', None, None])
        edited = render(document, {'term-000000': 'New line'})
        self.assertEqual(parse(edited).terms[0].speaker, 'Avery')

    def test_rejects_control_and_snapshot_changes(self):
        doc = parse(fixture())
        for changes in ({'term-000001': 'Changed'}, {'term-000000': 'bad <tag>'},
                        {'term-000000': ' edge '}, {'term-000000': '\ud800'}, {'missing': 'x'}):
            with self.assertRaises(Invalid): render(doc, changes)
        with self.assertRaises(Invalid): render(replace(doc, terms=()), {})

    def test_rejects_bad_locale_and_truncation(self):
        with self.assertRaises(Invalid): parse(fixture('ja'))
        with self.assertRaises(Invalid): parse(fixture().replace(string('pl'), string('en'), 1))
        with self.assertRaises(Invalid): parse(fixture().replace(string('one'), string('two'), 1))
        for raw in (fixture()[:-1], fixture()+b'\0'):
            with self.assertRaises(Invalid): parse(raw)

    def test_refuses_oversized_output_before_rebuild(self):
        from unittest.mock import patch
        raw=fixture();doc=parse(raw)
        with patch('plugins.vn_unity_container.unbound_i2_policy.MAX_SIZE',len(raw)+16):
            with self.assertRaises(Invalid):render(doc,{'term-000000':'x'*32})


if __name__ == '__main__': unittest.main()
