import json
import struct
import unittest

from plugins.vn_unity_container.naninovel_script import MAGIC, PRINT, VARIANT, NaninovelPrint
from scriptneko.sdk import FormatError


def string(value):
    raw = value.encode('utf8')
    return struct.pack('<I', len(raw)) + raw + bytes((-len(raw)) % 4)


def parameter(name):
    return [
        [1, 'StringParameter', name, -1, False],
        [2, '#840', 'value', -1, False],
        [2, '#928', 'hasValue', 1, True],
        [2, 'DynamicValue', 'dynamicValue', -1, False],
        [3, '#840', 'ValueText', -1, False],
        [3, '#981', 'Expressions', -1, False],
        [4, '#49', '#49', -1, False],
        [5, '#222', 'size', 4, False],
        [5, '#840', 'entry', -1, False],
    ]


def fixture(english='Hello', expression=''):
    main = [
        [0, '#263', 'root', -1, False],
        [1, 'ScriptLine', 'lines', -1, False],
        [2, '#49', '#49', -1, False],
        [3, '#222', 'size', 4, False],
        [3, '#814', 'data', 8, False],
        [1, 'ManagedReferencesRegistry', 'references', -1, False],
    ]
    reference = [[0, 'PrintText', 'root', -1, False], *parameter('Text'), *parameter('AuthorId')]
    schema = json.dumps([main, [[PRINT, reference]]]).encode('utf8')
    projection = MAGIC + struct.pack('<I', len(schema)) + schema
    body = struct.pack('<IIIq', 0, 2, 1, 1000) + b''.join(string(value) for value in PRINT)
    body += string(english) + struct.pack('<I', 1) + string('')
    body += struct.pack('<I', bool(expression)) + (string(expression) if expression else b'')
    body += string('Avery') + struct.pack('<I', 1) + string('') + struct.pack('<I', 0)
    return projection, body


class NaninovelPrintTests(unittest.TestCase):
    config = {'variant': VARIANT}

    def test_preserves_source_author_and_schema(self):
        projection, body = fixture('Hello\nagain')
        codec = NaninovelPrint()
        document = codec.parse(projection + body, self.config)
        unit, = document.units
        self.assertEqual(unit.speaker, 'Avery')
        self.assertEqual(codec.render(document, {}, self.config), projection + body)
        output = codec.render(document, {unit.key: 'Dzień dobry\nponownie'}, self.config)
        self.assertEqual(output, projection + body.replace(
            string('Hello\nagain'), string('Dzień dobry\nponownie')))
        self.assertEqual(codec.parse(output, self.config).units[0].speaker, 'Avery')
        with self.assertRaises(FormatError):
            codec.render(document, {unit.key: 'No line break'}, self.config)

    def test_dynamic_text_is_not_editable(self):
        projection, body = fixture(expression='variable')
        self.assertEqual(NaninovelPrint().parse(projection + body, self.config).units, ())
