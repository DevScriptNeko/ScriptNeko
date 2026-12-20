"""One native resource owner for English UI and lossless Tina rasters.

SPDX-License-Identifier: GPL-3.0-only
"""

from contextlib import ExitStack
from io import BytesIO
from tempfile import SpooledTemporaryFile

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError, FormatError
from .archive import _aliases, _size, _write
from .freeze import configuration, mapping
from .coffee2_stream_package import TextRecord
from .rgba_promotion_package import RgbaPhysicalPackage
from .tina_rgba import TinaRgbaPhysical
from .simple_textasset import decode
from .tina_ui import TinaUiFormat, VARIANT as UI, NOTES_VARIANT

SELECTED = frozenset(
    (
        "class-49/path-p245.textasset",
        "class-49/path-p248.textasset",
        "class-49/path-p259.textasset",
        "class-49/path-p264.textasset",
        "class-49/path-p249.textasset",
        "class-49/path-p258.textasset",
        "class-49/path-p240.textasset",
    )
)


def text_config(name):
    return {"variant": NOTES_VARIANT if name == "class-49/path-p240.textasset" else UI}


def fail(code, message):
    raise GameAssetError(code, message)


class TinaRgbaUiPhysical(TinaRgbaPhysical):
    codec_id = "vn_unity_container:tina-rgba-english-ui-physical"
    text_format = TinaUiFormat
    text_config = staticmethod(text_config)

    @classmethod
    def validate_config(cls, config):
        TinaRgbaPhysical.validate_config(config)
        if config.get("asset_file") != "ChristmasTina_Data/resources.assets":
            fail("config", "Select the exact Tina English UI SerializedFile owner")

    def inspect(self, sources, config, *, context):
        original = super().inspect(sources, config, context=context)
        try:
            cfg, sources = configuration(config), mapping(sources, 17)
        except ValueError as error:
            raise GameAssetError(
                "mapping", "Unstable Tina UI source mapping"
            ) from error
        asset = cfg["asset_file"]
        index = original.state.asset_index
        texts = []
        for member in index.members:
            if member.name not in SELECTED:
                continue
            if member.state.class_id != 49 or not 8 <= member.size <= 2 * 1024**2:
                fail("variant", "Selected English UI object differs")
            offset = index.state.data_offset + member.state.relative_offset
            raw = self.serialized.read(sources[asset], offset, member.size)
            try:
                self.text_format().parse(raw, self.text_config(member.name))
            except FormatError as error:
                raise GameAssetError(
                    "variant", "Selected English UI grammar differs"
                ) from error
            native = decode(raw)
            texts.append(
                ArchiveMember(
                    member.key,
                    member.name,
                    member.size,
                    TextRecord(asset, offset, native.prefix, native.bom),
                )
            )
        if len(texts) != len(SELECTED):
            fail("sources", "An exact English Tina UI object is missing")
        return ArchiveIndex(
            self.codec_id, original.members + tuple(texts), original.state
        )

    def project(self, sources, member, output):
        entry = member.state
        if type(entry) is TextRecord:
            for body in self.serialized.blocks(
                sources[entry.asset_file], entry.offset, member.size
            ):
                _write(output, body)
            return
        return super().project(sources, member, output)

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        try:
            sources = mapping(sources, 17)
            outputs = mapping(outputs, 17)
            replacements = mapping(replacements)
            config = configuration(config)
        except ValueError as error:
            raise GameAssetError(
                "mapping", "Invalid native Tina UI rebuild inputs"
            ) from error
        fresh = self.checked(sources, index, config, context)
        if set(outputs) != set(sources) or any(_size(out) for out in outputs.values()):
            fail("sources", "Exact empty native output group required")
        sinks = list(outputs.values())
        if any(_aliases(s, o) for s in sources.values() for o in sinks) or any(
            _aliases(a, b) for i, a in enumerate(sinks) for b in sinks[i + 1 :]
        ):
            fail("stream", "Native UI outputs must be independent")
        images, texts = {}, {}
        fmt = self.text_format()
        for key, incoming in replacements.items():
            member = fresh.member(key)
            if type(member.state) is not TextRecord:
                images[key] = incoming
                continue
            if any(_aliases(incoming, s) for s in (*sources.values(), *sinks)):
                fail("stream", "UI replacement aliases a native source or output")
            count = _size(incoming)
            if not 8 <= count <= 2 * 1024**2:
                fail("limit", "Native UI replacement exceeds its bounded object extent")
            raw = self.serialized.read(incoming, 0, count)
            if (
                _size(incoming) != count
                or self.serialized.read(incoming, 0, count) != raw
            ):
                fail("conflict", "UI replacement changed during capture")
            original = BytesIO()
            self.project(sources, member, original)
            fcfg = self.text_config(member.name)
            try:
                before, after = fmt.parse(original.getvalue(), fcfg), fmt.parse(
                    raw, fcfg
                )
            except FormatError as error:
                raise GameAssetError(
                    "metadata", "Unqualified English UI replacement"
                ) from error
            if [u.key for u in before.units] != [u.key for u in after.units]:
                fail("metadata", "English UI context identities changed")
            if fmt.render(before, {u.key: u.source for u in after.units}, fcfg) != raw:
                fail("metadata", "UI replacement changed ignored native metadata")
            if raw != original.getvalue():
                texts[key] = BytesIO(raw)
        asset = config["asset_file"]
        with ExitStack() as owned:
            if images:
                native = {
                    name: owned.enter_context(SpooledTemporaryFile(max_size=1024**2))
                    for name in sources
                }
                RgbaPhysicalPackage.rebuild(
                    self, sources, fresh, images, native, config, context=context
                )
            else:
                native = sources
            parsed = self.serialized.inspect(
                native[asset], self.serialized_config(config)
            )
            self.serialized.rebuild(
                native[asset],
                parsed,
                texts,
                outputs[asset],
                self.serialized_config(config),
            )
            for name in config["resource_files"]:
                for body in self.serialized.blocks(
                    native[name], 0, _size(native[name])
                ):
                    _write(outputs[name], body)
        self.checked(sources, index, config, context)
