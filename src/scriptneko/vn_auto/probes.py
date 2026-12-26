"""In-memory checks for a native member, independent of engine and filesystem."""

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from hashlib import sha256
import re

from scriptneko.formats import Document, FormatError, FormatRegistry
from scriptneko.game_assets import GameAssetError, GameAssetRegistry, ImageDocument
from scriptneko.game_assets.raster import decode_png_rgba, encode_rgba_png

from .model import Binding

_MARKUP = re.compile(r"[{}\[\]%$\u200b\\<]")
_MES_MARKUP = re.compile(r"[{}\[\]%$\u200b\\<@&\x00-\x1f\x7f]")


@dataclass(frozen=True)
class Probe:
    modified: bytes = field(repr=False)
    lines: int
    speaker_lines: int
    images: int
    verify: Callable[[bytes], None] = field(repr=False)


def _read(binding: Binding, data: bytes, assets: GameAssetRegistry, formats: FormatRegistry):
    if binding.kind == "dialogue":
        document = formats.parse(binding.codec_id, data, binding.config)
        if not document.units or not any(unit.source.strip() for unit in document.units):
            raise FormatError("empty", "No nonempty dialogue found")
        # FormatRegistry short-circuits {} to document.raw. Pass the original
        # values explicitly to exercise the actual writer, including controls.
        unchanged = {unit.key: unit.source for unit in document.units}
        if formats.render(document, unchanged, binding.config) != data:
            raise FormatError("verify", "Unedited dialogue changed its native bytes")
        return document
    if binding.kind == "image":
        image = assets.decode(binding.codec_id, data, binding.config)
        if assets.encode(image, {}, binding.config) != data:
            raise GameAssetError("verify", "Unedited image changed its native bytes")
        return image
    raise GameAssetError("config", "Unsupported member type")


def _counts(document: Document | ImageDocument) -> tuple[int, int, int]:
    if isinstance(document, ImageDocument):
        return 0, 0, 1
    units = document.units
    if (document.format_id == 'vn_kirikiri:kag' and len(units) >= 3
            and units[-2].key.endswith('-ruby-base')
            and units[-1].key == units[-2].key.removesuffix('base') + 'reading'):
        # The two editorial fields share one existing dialogue line and speaker.
        units = units[:-2]
    return len(units), sum(bool((unit.speaker or "").strip()) for unit in units), 0


def inspect_member(binding: Binding, data: bytes, assets: GameAssetRegistry,
                   formats: FormatRegistry) -> tuple[int, int, int]:
    """Parse every unit or frame and require byte-identical unedited export."""
    return _counts(_read(binding, data, assets, formats))


def _dialogue(binding: Binding, document: Document, formats: FormatRegistry, text: str) -> Probe:
    if not isinstance(text, str) or not text.strip():
        raise FormatError("text", "An edit probe requires nonempty text")
    # Prefer simple prose. When every slot has markup, prepend the probe
    # without parsing, evaluating or removing any engine-owned tokens.
    selected = None
    markup = _MES_MARKUP if binding.codec_id.startswith('vn_circus_crx:') else _MARKUP
    for unit in document.units:
        if (binding.codec_id == 'vn_kirikiri:kag'
                and binding.config.get('dialect') in ('io-ja-about', 'io-en-about', 'io-ja-eve')
                and unit.key.startswith(('ruby-', 'hint-'))):
            continue
        if (binding.codec_id == 'vn_kirikiri:kag' and binding.config.get('dialect') in ('cicadas', 'cicadas-en')
                and unit.key.startswith(('exruby-', 'endtitle-'))):
            # A probe must not edit just one side of a segmented ruby pair.
            continue
        if not unit.source.strip() or unit.source == text:
            continue
        if not markup.search(unit.source):
            selected = unit
            break
        if selected is None or len(unit.source) < len(selected.source):
            selected = unit
    if selected is None:
        raise FormatError("empty", "No distinct editable dialogue found")
    if (markup.search(selected.source) or binding.config.get('mode') in ('selection-menu', 'system-string-zh-cn')
            or (binding.codec_id == 'vn_kirikiri:kag' and str(binding.config.get('dialect')).startswith('ui-')
                and '&' in selected.source)):
        text = f"{text} {selected.source}"
    expected = tuple(replace(unit, source=text) if unit.key == selected.key else unit for unit in document.units)
    changed = formats.render(document, {selected.key: text}, binding.config)
    if changed == document.raw:
        raise FormatError("verify", "Dialogue edit was not written")

    def verify(raw: bytes) -> None:
        if raw != changed:
            raise FormatError("verify", "Rebuilt archive changed native dialogue bytes")
        fresh = formats.parse(binding.codec_id, raw, binding.config)
        if fresh.units != expected:
            raise FormatError("verify", "Edited dialogue, ordering or speaker changed during readback")

    verify(changed)
    return Probe(changed, *_counts(document), verify)


def _pixel(pixels: bytes) -> bytes | None:
    match = re.search(rb"[^\0]", pixels[3::4])
    if not match:
        return None
    start = match.start() * 4
    rgb = pixels[start:start + 3]
    # An existing color with identical alpha can also be represented by
    # palette-based images. Bound the search even for a flat-color atlas.
    for offset in range(start + 4, min(start + 4096, len(pixels)), 4):
        other = pixels[offset:offset + 3]
        if other != rgb and pixels[offset + 3] == pixels[start + 3]:
            rgb = other
            break
    else:
        rgb = bytes(255 - channel for channel in rgb)
    changed = bytearray(pixels)
    changed[start:start + 3] = rgb
    return bytes(changed)


def _image(binding: Binding, document: ImageDocument, assets: GameAssetRegistry, *, transparent_png=False) -> Probe:
    replacement = {}
    expected = []
    for frame in document.frames:
        width, height, pixels = decode_png_rgba(frame.png)
        if not replacement:
            edited = _pixel(pixels)
            if binding.codec_id in ('vn_kirikiri:jpeg', 'vn_kirikiri:seven-days-jpeg-metadata'):
                # The generic writer requires exact representability. A neutral
                # solid test canvas also gives a deterministic pixel witness
                # for the explicitly lossy, title-specific JPEG codec.
                edited = b'\x00\x00\x00\xff' * (width * height)
                if edited == pixels:
                    edited = b'\xff' * len(pixels)
            if edited is None and (binding.codec_id == 'vn_kirikiri:tlg5-rgba' or
                                   (transparent_png and binding.codec_id == 'vn_kirikiri:png'
                                    and binding.config.get('format') == 'png') or
                                   binding.config.get('variant') == 'marco-pimg-tlg5-v1') and len(pixels) >= 4:
                # The stock button can be a fully transparent straight-alpha
                # surface. Make one pixel visible only in the temporary trial.
                edited = pixels[:3] + b'\xff' + pixels[4:]
            if edited is not None:
                pixels = edited
                replacement[frame.frame_id] = encode_rgba_png(width, height, pixels)
                del edited
        expected.append((frame.frame_id, width, height, sha256(pixels).digest()))
        del pixels
    if not replacement:
        raise GameAssetError("empty", "No visible pixel found")
    changed = assets.encode(document, replacement, binding.config)
    if changed == document.raw:
        raise GameAssetError("verify", "Image edit was not written")

    def verify(raw: bytes) -> None:
        if raw != changed:
            raise GameAssetError("verify", "Rebuilt archive changed native image bytes")
        fresh = assets.decode(binding.codec_id, raw, binding.config)
        if len(fresh.frames) != len(expected):
            raise GameAssetError("verify", "Edited image changed its frame count")
        for frame, wanted in zip(fresh.frames, expected, strict=True):
            width, height, pixels = decode_png_rgba(frame.png)
            if (frame.frame_id, width, height, sha256(pixels).digest()) != wanted:
                raise GameAssetError("verify", "Image frame geometry or pixels changed during readback")

    verify(changed)
    return Probe(changed, *_counts(document), verify)


def probe(binding: Binding, data: bytes, assets: GameAssetRegistry,
          formats: FormatRegistry, text: str, *, transparent_png=False) -> Probe:
    """Verify one edit now and supply the same check for fresh archive bytes."""
    document = _read(binding, data, assets, formats)
    if isinstance(document, ImageDocument):
        return _image(binding, document, assets, transparent_png=transparent_png)
    return _dialogue(binding, document, formats, text)
