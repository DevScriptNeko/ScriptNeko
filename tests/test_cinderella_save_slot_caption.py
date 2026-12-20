"""Checks for opted-in Cinderella source scope and native caption grammar."""
import unittest

from plugins.vn_renpy_container.compiled import RPC2_VARIANT
from plugins.vn_renpy_container.compiled_save_slot_caption import empty_caption
from plugins.vn_renpy_container.compiled_ui import CompiledDisplayText, string_positions
from scriptneko.sdk import FormatError

from test_renpy_compiled_ui import display, fixture


class SaveSlotCaptionTests(unittest.TestCase):
    def test_exact_caption_argument_is_projected(self):
        source = 'file_date = FileTime(slot, format="%m-%d-%y", empty=_(u"Żółty tekst"))'
        value, = string_positions(source, "save-slot-empty")
        start, end, caption = value
        self.assertEqual(caption, "Żółty tekst")
        self.assertEqual(source[start:end], 'u"Żółty tekst"')

    def test_controls_and_secondary_expressions_are_never_candidates(self):
        for source in (
            'file_date = Another(slot, format="%m-%d-%y", empty="Caption")',
            'file_date = FileTime(not_slot, format="%m-%d-%y", empty="Caption")',
            'file_date = FileTime(slot, format="%A", empty="Caption")',
            'file_date = FileTime(slot, format="%m-%d-%y", empty=another("Caption"))',
            'file_date = FileTime(slot, format="%m-%d-%y")',
            'file_time = FileTime(slot, format="%m-%d-%y", empty="Caption")',
            'file_date = FileTime(slot, format="%m-%d-%y", empty="Caption"); side_effect()',
        ):
            with self.subTest(source=source):
                self.assertIsNone(empty_caption(source))

    def test_legacy_projection_and_false_opt_in_are_unchanged(self):
        codec = CompiledDisplayText()
        source = fixture([display('"Owned label"')], variant=RPC2_VARIANT)
        config = {"variant": RPC2_VARIANT}
        document = codec.parse(source, config)
        self.assertEqual([unit.source for unit in document.units], ["Owned label"])
        self.assertEqual(codec.render(document, {}, config), source)
        for invalid in (
            {"legacy_save_slot_caption": False},
            {"legacy_save_slot_caption": 1},
            {"legacy_save_slot_caption": True, "variant": "generic"},
            {"legacy_save_slot_caption": True, "legacy_render_literals": True},
            {"legacy_save_slot_caption": True},
        ):
            with self.subTest(invalid=invalid), self.assertRaises(FormatError):
                codec.parse(source, {**config, **invalid})
