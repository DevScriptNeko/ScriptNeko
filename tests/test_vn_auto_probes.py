"""Static verification must reject silent no-ops, lossy edits and collateral changes."""

from dataclasses import replace

import pytest

from plugins.vn_renpy_container.scenario import RpySourceLiterals, VARIANT
from scriptneko.formats import Document, FormatError, FormatRegistry, Unit
from scriptneko.game_assets import GameAssetError, GameAssetRegistry, ImageDocument, ImageFrame
from scriptneko.game_assets.raster import decode_png_rgba, encode_rgba_png
from scriptneko.vn_auto.model import Binding
from scriptneko.vn_auto.probes import inspect_member, probe


class Dialogue:
    api_version = 1
    format_id = "owned:script"

    def __init__(self, mode="correct"):
        self.mode = mode

    def parse(self, raw, config):
        units = [Unit(str(n), line, speaker="A" if n == 1 else None, order=n)
                 for n, line in enumerate(raw.decode().split("|"))]
        if "Changed" in raw.decode():
            if self.mode == "speaker":
                units[1] = replace(units[1], speaker=None)
            elif self.mode == "other":
                units[-1] = replace(units[-1], source="Lost")
            elif self.mode == "missing":
                units.pop()
        return Document(self.format_id, raw, tuple(units), None)

    def render(self, document, translations, config):
        output = "|".join(translations.get(u.key, u.source) for u in document.units).encode()
        if self.mode == "noop" and output == document.raw:
            return output + b"!"
        return document.raw if self.mode == "ignored" else output


_D = Binding("dialogue", Dialogue.format_id)
_DATA = b"|First|Other"


def _formats(mode="correct"):
    formats = FormatRegistry()
    formats.register(Dialogue(mode))
    return formats


def test_probe_dialogue_checks_source_speaker_and_fresh_container_bytes():
    assets, formats = GameAssetRegistry(), _formats()
    assert inspect_member(_D, _DATA, assets, formats) == (3, 1, 0)
    result = probe(_D, _DATA, assets, formats, "Changed")
    assert result.modified == b"|Changed|Other"
    assert (result.lines, result.speaker_lines, result.images) == (3, 1, 0)
    result.verify(b"|Changed|Other")
    with pytest.raises(FormatError):
        result.verify(_DATA)
    formats.get(_D.codec_id).mode = "speaker"
    with pytest.raises(FormatError):
        result.verify(result.modified)


@pytest.mark.parametrize("mode", ["noop", "ignored", "speaker", "other", "missing"])
def test_probe_rejects_broken_dialogue_roundtrip(mode):
    with pytest.raises(FormatError):
        probe(_D, _DATA, GameAssetRegistry(), _formats(mode), "Changed")


@pytest.mark.parametrize(("data", "text"), [(b"   ", "Changed"), (b"Changed", "Changed"), (_DATA, "")])
def test_probe_rejects_vacuous_dialogue_proof(data, text):
    with pytest.raises(FormatError):
        probe(_D, data, GameAssetRegistry(), _formats(), text)


def test_inspection_exercises_the_adapter_even_for_a_noop():
    with pytest.raises(FormatError, match="native bytes"):
        inspect_member(_D, _DATA, GameAssetRegistry(), _formats("noop"))


@pytest.mark.parametrize("line", ["{i}Hello{/i}, [hero]!", "Progress 50%%", "Any\u200bwhere"])
def test_probe_keeps_markup_in_source_with_only_one_renpy_slot(line):
    source = f'label start:\n    actor "{line}"\n'.encode()
    formats = FormatRegistry()
    formats.register(RpySourceLiterals())
    binding = Binding("dialogue", RpySourceLiterals.format_id, {"variant": VARIANT, "characters": ["actor"]})
    result = probe(binding, source, GameAssetRegistry(), formats, "Próba")
    unit, = formats.parse(binding.codec_id, result.modified, binding.config).units
    assert unit.source == "Próba " + line and unit.speaker == "actor"
    assert result.speaker_lines == 1
    result.verify(result.modified)
    with pytest.raises(FormatError):
        probe(binding, source, GameAssetRegistry(), formats, "{i}inject{/i}")


class Atlas:
    codec_id = "owned:atlas"
    version = "1.0.0"
    api_version = 1
    can_write = True

    def __init__(self, mode="correct"):
        self.mode = mode

    def decode(self, raw, config):
        frames = tuple(ImageFrame(str(i), encode_rgba_png(1, 1, raw[i:i + 4]), 1, 1)
                       for i in range(0, len(raw), 4))
        return ImageDocument(self.codec_id, raw, frames)

    def encode(self, document, replacements, config):
        if not replacements:
            return document.raw + b"oops" if self.mode == "noop" else document.raw
        output = b"".join(decode_png_rgba(replacements.get(f.frame_id, f.png))[2] for f in document.frames)
        if self.mode == "lossy":
            return output[:-1] + b"\x7f"
        if self.mode == "other":
            return b"\x42" + output[1:]
        if self.mode == "missing":
            return output[4:]
        return document.raw if self.mode == "ignored" else output


_I = Binding("image", Atlas.codec_id)
_PIXELS = bytes([0, 0, 0, 0, 5, 65, 12, 144])


def _assets(mode="correct"):
    assets = GameAssetRegistry()
    assets.register_image_codec(Atlas(mode))
    return assets


def test_probe_counts_one_image_and_checks_all_frames_including_transparent_pixels():
    assets, formats = _assets(), FormatRegistry()
    assert inspect_member(_I, _PIXELS, assets, formats) == (0, 0, 1)
    result = probe(_I, _PIXELS, assets, formats, "")
    assert (result.lines, result.speaker_lines, result.images) == (0, 0, 1)
    assert result.modified == bytes([0, 0, 0, 0, 250, 190, 243, 144])
    result.verify(result.modified)
    with pytest.raises(GameAssetError):
        result.verify(_PIXELS)


@pytest.mark.parametrize("mode", ["noop", "ignored", "lossy", "other", "missing"])
def test_probe_rejects_broken_image_roundtrip(mode):
    with pytest.raises(GameAssetError):
        probe(_I, _PIXELS, _assets(mode), FormatRegistry(), "")


def test_probe_does_not_claim_a_visible_edit_for_fully_transparent_images():
    with pytest.raises(GameAssetError, match="visible"):
        probe(_I, b"\0" * 8, _assets(), FormatRegistry(), "")


def test_inspection_rejects_unknown_kinds():
    with pytest.raises(GameAssetError):
        inspect_member(Binding("unknown", "owned:x"), _DATA, GameAssetRegistry(), FormatRegistry())
