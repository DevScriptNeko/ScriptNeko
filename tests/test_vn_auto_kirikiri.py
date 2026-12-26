"""Profile-free detection and fresh native reads on synthetic fixtures only."""

import codecs
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from plugins.vn_kirikiri.archive import CHAIN_VARIANT, VARIANT, XP3ArchiveCodec
from plugins.vn_kirikiri.plugin import setup
from plugins.vn_kirikiri.scenario import KagScenario
from plugins.vn_kirikiri.seven_days_japanese_paired_display import SevenDaysJapanesePairedDisplay
from plugins.vn_kirikiri.tlg5 import Native, Tlg5OpaqueAdditive, Tlg5Rgba, encode
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.sdk import GameAssetError, PluginContext, RasterImageCodec, decode_png_rgba, encode_rgba_png
from scriptneko.vn_auto import kirikiri
from scriptneko.vn_auto.model import Binding, Container
from scriptneko.vn_auto.scan import scan
from tests.test_rewrite_xp3 import chain_fixture, fixture


_PATH = "assets/DATA.XP3"
_KAG = "scenario/Start.KS"
_PNG = "image/Scene.PnG"
_TEXT = "*intro\r\n@image storage=Scene.png\r\n短い台詞です[p]\r\n"
_PIXELS = b"\x10\x20\x30\xff"
_GUARD = '[if exp="kag.FBFPrepareLanguage() == 0"]'


def _pair(left, right, speaker="A"):
    return f"[ps n={speaker}]\r\n{_GUARD}\r\n{left}[p]\r\n[else]\r\n[「]{right}[」]\r\n[endif]\r\n"


def _utf16(text):
    return codecs.BOM_UTF16_LE + text.encode("utf-16-le")


def _detect(data):
    return kirikiri.candidates(_PATH, data[:65536], frozenset({_PATH.casefold()}))


def _binding(name, data):
    return kirikiri.binding(_PATH, name, data, frozenset({name.casefold()}))


def _read(codec, source, index, member, config):
    result = BytesIO()
    codec.read_member(source, index, member.key, result, config)
    return result.getvalue()


class KiriKiriDetectionTests(unittest.TestCase):
    def test_requires_standalone_signature_and_valid_index_type(self):
        raw = fixture()
        self.assertFalse(kirikiri.interested("game.exe"))
        self.assertFalse(kirikiri.candidates("game.exe", raw, frozenset()))
        for invalid in (b"", raw[:18], b"MZ" + raw, raw[:11] + bytes(8), fixture(index_flag=0x40)):
            self.assertFalse(_detect(invalid))
        for zipped in (False, True):
            choice, = _detect(fixture(zipped_index=zipped))
            self.assertEqual(choice, Container("vn_kirikiri:xp3", {"variant": VARIANT}))
        late = fixture([(_KAG, [(0, b"x" * 65536)])])
        choice, = _detect(late)
        self.assertEqual(choice.config["variant"], CHAIN_VARIANT)
        self.assertEqual(XP3ArchiveCodec().inspect(BytesIO(late), choice.config).members[0].name, _KAG)

    def test_no_protected_or_bad_checksum_fallback(self):
        raw = fixture(flags=0x80000000)
        candidate, = _detect(raw)
        codec = XP3ArchiveCodec()
        with self.assertRaises(GameAssetError) as error:
            codec.inspect(BytesIO(raw), candidate.config)
        self.assertEqual(error.exception.code, "protected")
        raw = fixture(bad_checksum=True)
        candidate, = _detect(raw)
        stream = BytesIO(raw)
        index = codec.inspect(stream, candidate.config)
        with self.assertRaises(GameAssetError) as error:
            _read(codec, stream, index, index.members[0], candidate.config)
        self.assertEqual(error.exception.code, "checksum")

    def test_scenario_encodings_and_strict_reparse(self):
        for encoding, prefix in (
            ("utf-8-sig", b""), ("utf-16-le", codecs.BOM_UTF16_LE),
            ("utf-16-be", codecs.BOM_UTF16_BE), ("utf-8", b""), ("cp932", b""),
        ):
            with self.subTest(encoding=encoding):
                raw = prefix + _TEXT.encode(encoding)
                item = _binding(_KAG, raw)
                self.assertEqual(item, Binding("dialogue", "vn_kirikiri:kag",
                                               {"variant": "kag-text-v1", "encoding": encoding}))
                scenario = KagScenario()
                document = scenario.parse(raw, item.config)
                self.assertEqual([u.source for u in document.units], ["短い台詞です"])
                self.assertEqual(scenario.render(document, {}, item.config), raw)
                if encoding == "cp932":
                    with self.assertRaisesRegex(ValueError, "not representable"):
                        scenario.render(document, {document.units[0].key: "😀"}, item.config)

    def test_ambiguous_binary_and_unrelated_input_are_not_accepted(self):
        for name in ("script.tjs", "script.ks.dll", "script.ks.bak", "photo.jpg", "story.ks.tmp"):
            self.assertFalse(kirikiri.member_candidate(_PATH, name))
            self.assertIsNone(_binding(name, _TEXT.encode()))
        for raw in (
            b"Hello[p]", b"\xa1Hello[p]", "猫[p]".encode(), b"\xef\xbb\xbfNo marker", b"\xef\xbb\xbf[[p]",
            b"\xef\xbb\xbf\0[p]", b"\xef\xbb\xbf\xff[p]", b"\xfe\xff\x00",
            b"\xef\xbb\xbf\x01[p]", _TEXT.encode("utf-32"), _TEXT.encode("utf-16-le"),
        ):
            self.assertIsNone(_binding(_KAG, raw))
        self.assertIsNone(_binding(_PNG, b"Not a PNG"))
        self.assertIsNone(_binding("image.tlg", b"TLG6.0\0raw\x1a\x04"))

    def test_system_and_plugin_scripts_are_not_game_dialogue(self):
        raw = codecs.BOM_UTF16_LE + _TEXT.encode("utf-16-le")
        for name in (
            "data/Plugin/options.ks", "gsys/scn/scene.KS", "KAGPlugin/init.ks",
            "MACRO.ks", "Debug/test.ks", "data/system/Menu.ks", r"Data\Macros\Labels.ks",
        ):
            with self.subTest(name=name):
                self.assertIsNone(_binding(name, raw))
        self.assertEqual(_binding("data/scenario/PluginStory.ks", raw).kind, "dialogue")
        self.assertEqual(_binding("system/menu.png", encode_rgba_png(1, 1, _PIXELS)).kind, "image")

    def test_scenarios_with_positioning_or_wait_but_no_page_tags(self):
        for cue in ("@locate x=10", "[locate y=20]", "@wait time=100", "[wait time=100]"):
            raw = codecs.BOM_UTF16_LE + (cue + "\r\nThe star is gone.\r\n").encode("utf-16-le")
            item = _binding(_KAG, raw)
            self.assertEqual(item.kind, "dialogue")
            document = KagScenario().parse(raw, item.config)
            self.assertEqual([u.source for u in document.units], ["The star is gone."])
        self.assertIsNone(_binding(_KAG, codecs.BOM_UTF8 + b"@waiting\r\nNot a wait tag."))

    def test_exact_paired_kag_edits_japanese_and_keeps_source_speakers(self):
        body = "; " + _GUARD + "\r\n" + _pair("Good evening.", "こんばんは。") + _pair("How are you?", "元気ですか。", "B")
        raw = _utf16(body)
        item = _binding("unfamiliar/chapter.ks", raw)
        self.assertEqual(item, Binding("dialogue", "vn_kirikiri:seven-days-ja-paired-display",
                                       {"variant": "seven-days-ja-paired-display-v1"}))
        codec = SevenDaysJapanesePairedDisplay()
        doc = codec.parse(raw, item.config)
        self.assertEqual([(u.source, u.speaker) for u in doc.units], [("こんばんは。", "A"), ("元気ですか。", "B")])
        self.assertEqual(codec.render(doc, {u.key: u.source for u in doc.units}, item.config), raw)
        changed = codec.render(doc, {doc.units[0].key: "Dobry wieczór."}, item.config)
        self.assertEqual(changed, _utf16(body.replace("こんばんは。", "Dobry wieczór.")))
        fresh = SevenDaysJapanesePairedDisplay().parse(changed, item.config)
        self.assertEqual([(u.source, u.speaker) for u in fresh.units], [("Dobry wieczór.", "A"), ("元気ですか。", "B")])

    def test_unproven_paired_grammar_never_falls_back_to_generic_kag(self):
        pair = _pair("Good evening.", "こんばんは。")
        body = pair * 2
        for value in (
            pair, body.replace("[ps n=A]", ""), body.replace("== 0", "== 1"),
            body.replace("Good evening.", "こんにちは。"), body.replace("こんばんは。", "Welcome"),
            body.replace("こんばんは。", "世界"), body.replace("[else]", "[elsif]"),
            body + _pair("こんにちは。", "Good morning."), body + _pair("行きます。", "Go"), body + _pair("Morning", "Bonsoir."),
            "@iscript\n" + body + "@endscript\n", "[macro name=demo]\n" + body + "[endmacro]\n",
            "@ignore\n" + body + "@endignore\n", body + "\0",
        ):
            self.assertIsNone(_binding(_KAG, _utf16(value)))
        self.assertIsNone(_binding(_KAG, codecs.BOM_UTF8 + body.encode()))
        self.assertIsNone(_binding("plugins/chapter.ks", _utf16(body)))

    def test_japanese_plan_excludes_ambiguous_alternates_and_rejects_mixed_generic_sources(self):
        def providers(ids):
            self.assertEqual(ids, ("vn_kirikiri",))
            context = PluginContext(ids[0])
            setup(context)
            assets, formats = GameAssetRegistry(), FormatRegistry()
            for codec in context.archive_codecs.values():
                assets.register_archive_codec(codec)
            for reader in context.formats.values():
                formats.register(reader)
            return assets, formats

        valid = _utf16(_pair("Good evening.", "こんばんは。") + _pair("Morning.", "おはよう。", "B"))
        uncertain = _utf16((_pair("本当に？", "ほんとうに？") + "Outside text[p]\r\n") * 2)
        with TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "story.xp3"
            source.write_bytes(fixture([(_KAG, [(1, valid)]), ("ambiguous.ks", [(1, uncertain)])]))
            result = scan(root, providers, target_locale="pl")
            self.assertEqual(result.profile.source_locales, ("ja",))
            self.assertEqual((result.lines, result.speaker_lines), (2, 2))
            self.assertEqual(result.issues["unsupported"], 1)
            self.assertEqual(result.profile.sources[0].rules[0].pattern, _KAG)
            (root / "second.xp3").write_bytes(fixture([("generic.ks", [(0, _utf16("Morning.[p]"))])]))
            result = scan(root, providers, target_locale="pl")
            self.assertIsNone(result.profile)
            self.assertIn("ambiguous", result.issues)
            self.assertEqual(result.lines, 0)

    def test_tlg5_compositing_is_explicit(self):
        for wrapped, channels, cls in (
            (False, 4, Tlg5Rgba), (True, 4, Tlg5Rgba), (True, 3, Tlg5OpaqueAdditive),
        ):
            raw = encode(Native(1, 1, 1, wrapped, _PIXELS, channels), _PIXELS)
            item = _binding("sprite.tlg", raw)
            self.assertEqual(item, Binding("image", cls.codec_id, {"variant": cls.variant}))
            document = cls().decode(raw, item.config)
            self.assertEqual(cls().encode(document, {}, item.config), raw)
            edited = b"\x50" + _PIXELS[1:]
            fresh = cls().encode(document, {"image": encode_rgba_png(1, 1, edited)}, item.config)
            self.assertEqual(decode_png_rgba(cls().decode(fresh, item.config).frames[0].png), (1, 1, edited))
            if wrapped:
                self.assertIsNone(_binding("sprite.tlg", raw[:-1] + b";"))
                self.assertIsNone(_binding("sprite.tlg", raw + b"extra"))

    def test_chained_archive_mixed_edit_and_fresh_native_read(self):
        png = encode_rgba_png(1, 1, _PIXELS)
        raw = chain_fixture([[], [(_KAG, [(1, _TEXT.encode())])],
                             [(_PNG, [(0, png)]), ("opaque.dat", [(0, b"keep")])]], [False, True, False])
        choice, = _detect(raw)
        self.assertEqual(choice, Container("vn_kirikiri:xp3", {"variant": CHAIN_VARIANT}))
        archive, source = XP3ArchiveCodec(), BytesIO(raw)
        index = archive.inspect(source, choice.config)
        ks, image, other = index.members
        text_raw, png_raw = (_read(archive, source, index, item, choice.config) for item in (ks, image))
        text_rule, img_rule = _binding(ks.name, text_raw), _binding(image.name, png_raw)
        self.assertEqual(img_rule, Binding("image", "vn_kirikiri:png", {"format": "png"}))
        scenario, raster = KagScenario(), RasterImageCodec(img_rule.codec_id)
        document = scenario.parse(text_raw, text_rule.config)
        picture = raster.decode(png_raw, img_rule.config)
        unchanged = BytesIO()
        archive.rebuild(source, index, {
            ks.key: BytesIO(scenario.render(document, {}, text_rule.config)),
            image.key: BytesIO(raster.encode(picture, {}, img_rule.config)),
        }, unchanged, choice.config)
        self.assertEqual(unchanged.getvalue(), raw)
        edited, pixels = BytesIO(), b"\x32" + _PIXELS[1:]
        archive.rebuild(source, index, {
            ks.key: BytesIO(scenario.render(document, {document.units[0].key: "Cześć"}, text_rule.config)),
            image.key: BytesIO(raster.encode(picture, {picture.frames[0].frame_id: encode_rgba_png(1, 1, pixels)},
                                            img_rule.config)),
        }, edited, choice.config)
        fresh = XP3ArchiveCodec()
        new_index = fresh.inspect(edited, choice.config)
        text, artwork, preserved = (_read(fresh, edited, new_index, entry, choice.config) for entry in new_index.members)
        self.assertEqual(KagScenario().parse(text, text_rule.config).units[0].source, "Cześć")
        frame, = RasterImageCodec(img_rule.codec_id).decode(artwork, img_rule.config).frames
        self.assertEqual(decode_png_rgba(frame.png), (1, 1, pixels))
        self.assertEqual(other.name, "opaque.dat")
        self.assertEqual(preserved, b"keep")
