# SPDX-License-Identifier: GPL-3.0-only
from struct import pack, unpack_from
from unittest import TestCase

from plugins.vn_circus_crx.mes import NightshadeMes, NightshadeMesChoices, NightshadeMesMenu, VARIANT, encode
from scriptneko.sdk import FormatError


class NightshadeMesTests(TestCase):
    def setUp(self):
        self.codec = NightshadeMes()
        self.config = {'variant': VARIANT}
        line = b'\x4f' + encode('Aki') + b'\0\x50' + encode('@iHello@-') + b'\0'
        boundary = 3 + len(line) + 3
        self.native = (pack('<IIIHH', 2, 3, 0x80000000 | boundary, 42, 7)
                       + b'\x71\x08\0' + line + b'\x03\x01\0'
                       + b'\x50' + encode('Goodbye') + b'\0')

    def test_longer_text_relocates_label_and_retains_speaker_and_metadata(self):
        original = self.codec.parse(self.native, self.config)
        first, second = original.units
        self.assertEqual(first.speaker, 'Aki')
        self.assertIsNone(second.speaker)
        self.assertEqual(self.codec.render(original, {}, self.config), self.native)
        edited = self.codec.render(original, {first.key: '@iHello there@-'}, self.config)
        self.assertEqual(unpack_from('<I', edited, 8)[0], unpack_from('<I', self.native, 8)[0] + 6)
        self.assertEqual(edited[12:19], self.native[12:19])
        self.assertEqual(self.codec.parse(edited, self.config).units[1], second)
        self.assertEqual(self.codec.parse(edited, self.config).units[0].speaker, 'Aki')

    def test_rejects_changed_controls_and_incorrect_label_pointer(self):
        original = self.codec.parse(self.native, self.config)
        with self.assertRaises(FormatError):
            self.codec.render(original, {original.units[0].key: 'No controls'}, self.config)
        with self.assertRaises(FormatError):
            self.codec.parse(self.native[:8] + pack('<I', 8) + self.native[12:], self.config)

    def test_choice_and_unshifted_menu_keep_native_encodings_and_controls(self):
        choice = b"\x51" + encode("Take the other route") + b"\0"
        prompt = b"\x43" + "Return?\nContinue?".encode("cp932") + b"\0"
        native = pack("<IIH", 1, 3, 42) + b"\x71\x08\0" + choice + prompt
        choice_codec = NightshadeMesChoices()
        choice_config = {"variant": choice_codec.variant}
        self.assertEqual(
            [(u.key, u.source, u.speaker) for u in choice_codec.parse(native, choice_config).units],
            [("choice-000001", "Take the other route", None)],
        )
        self.assertFalse(self.codec.parse(native, self.config).units)
        menu_codec = NightshadeMesMenu()
        menu_config = {"variant": menu_codec.variant}
        doc = menu_codec.parse(native, menu_config)
        self.assertEqual(menu_codec.render(doc, {}, menu_config), native)
        edited = menu_codec.render(doc, {"menu-000001": "Cancel?\nConfirm?"}, menu_config)
        self.assertIn(b"\x43Cancel?\nConfirm?\0", edited)
        self.assertEqual(menu_codec.parse(edited, menu_config).units[0], doc.units[0])
        with self.assertRaises(FormatError):
            menu_codec.render(doc, {"menu-000001": "Missing line break"}, menu_config)
