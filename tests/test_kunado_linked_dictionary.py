import unittest
from plugins.vn_kirikiri.kunado_linked_dictionary import (
    VARIANT, LinkedKunadoDictionary, assignments, encode_links, envelope, split,
)
from scriptneko.sdk import FormatError


class KunadoSpeakerProjectionTest(unittest.TestCase):
    def test_literal_assignments_and_native_export(self):
        scenario = (
            b'@api_message_code_out sc="chapter" mes_no="row" char_no=1 '
            b'emo_no=2 face=-1 name_no="alice" se="voice"\r\n'
            b';@api_message_code_out sc="chapter" mes_no="not-a-row" char_no=1 '
            b'emo_no=2 face=-1 name_no="other" se="voice"\r\n'
        )
        self.assertEqual(list(assignments(scenario)), [('chapter', 'row', 'alice')])
        native = b'tf.nowMessageLang="chapter";tf.langScenario=%["row"=>"Hello."];'
        metadata = encode_links({'row': 'alice'})
        raw = envelope(native, metadata)
        codec = LinkedKunadoDictionary()
        cfg = {'variant': VARIANT}
        doc = codec.parse(raw, cfg)
        self.assertEqual((doc.units[0].source, doc.units[0].speaker), ('Hello.', 'alice'))
        self.assertEqual(codec.render(doc, {}, cfg), raw)
        changed = codec.render(doc, {doc.units[0].key: 'Welcome.'}, cfg)
        self.assertEqual(split(changed), (native.replace(b'Hello.', b'Welcome.'), metadata))
        self.assertEqual(codec.parse(changed, cfg).units[0].speaker, 'alice')

    def test_refuses_arbitrary_speaker_keys(self):
        codec = LinkedKunadoDictionary()
        native = b'tf.nowMessageLang="chapter";tf.langScenario=%["row"=>"Hello."];'
        with self.assertRaises(FormatError):
            codec.parse(envelope(native, encode_links({'missing': 'alice'})), {'variant': VARIANT})
