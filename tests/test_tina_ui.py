"""Owned contextual strings and same-owner native UI/raster writes."""

from io import BytesIO
from struct import pack
from hashlib import sha256
import pytest

from scriptneko.sdk import (
    FormatError,
    GameAssetError,
    NativePackageContext,
    encode_rgba_png,
)
from plugins.vn_unity_container.tina_ui import TinaUiFormat, VARIANT, NOTES_VARIANT
from plugins.vn_unity_container import tina_ui as ui_module
from plugins.vn_unity_container.tina_ui_package import TinaRgbaUiPhysical, text_config
from plugins.vn_unity_container.tina_rgba import TinaRgbaImage, UNITY
from plugins.vn_unity_container.texture_package import VARIANT as PACKAGE
from tests.test_rewrite_unity_serialized import fixture, text
from scriptneko.game_assets import GameAssetRegistry, profile_from_dict
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets.workspace import create_workspace, export_workspace
from plugins.vn_unity_container.serialized import (
    SerializedArchiveCodec,
    VARIANT as SERIALIZED,
)


def ui(
    name="SoundDescEN", body='msgctxt "OWNED.KEY"\nmsgstr ""\n"Owned\\n"\n"continued"\n'
):
    return text(name) + text(body)


def test_multiline_and_escaped_quotes_are_canonical_native_values():
    codec, cfg = TinaUiFormat(), {"variant": VARIANT}
    raw = ui()
    doc = codec.parse(raw, cfg)
    assert doc.units[0].source == "Owned\ncontinued"
    assert codec.render(doc, {}, cfg) == raw
    target = 'Changed \U0001f408\n"quoted"'
    output = codec.render(doc, {doc.units[0].key: target}, cfg)
    assert codec.parse(output, cfg).units[0].source == target
    with pytest.raises(FormatError):
        codec.render(doc, {doc.units[0].key: "Dropped newline"}, cfg)
    with pytest.raises(FormatError):
        codec.parse(ui(body='msgctxt "OWNED.KEY"\nmsgstr "Bad\\tvalue"\n'), cfg)
    with pytest.raises(FormatError):
        codec.parse(ui(name="NoteTextSC"), cfg)


def owned_notes(monkeypatch):
    body = 'msgctxt "OWNED.BAD"\nmsgstr "malformed\n\n#. OWNED.GOOD\nmsgctxt "OWNED.GOOD"\nmsgstr "Owned"\n'
    stop = body.index('msgctxt "OWNED.GOOD"')
    monkeypatch.setattr(
        ui_module,
        "OPAQUE_NOTES",
        {"OWNED.BAD": sha256(body[:stop].encode()).hexdigest()},
    )
    return body


def owned_group(monkeypatch):
    notes = owned_notes(monkeypatch)
    pixels = pack("<HHI", 65535, 0, 0x55555555)
    header = text("Owned BC") + pack("<iB", 4, 0)
    header += bytes(-len(header) % 4)
    header += pack("<5i", 2, 2, len(pixels), 10, 1) + b"\0"
    header += bytes(-len(header) % 4)
    header += (
        pack("<ii", 1, 2)
        + bytes(32)
        + pack("<iII", 0, 3, len(pixels))
        + text("resources.assets.resS")
    )
    objects = [(1, 28, header), (900, 1, b"owned opaque")]
    for identity, name in (
        (245, "ChapterTextEN"),
        (248, "SoundTitleEN"),
        (259, "SystemTextEN"),
        (264, "SoundDescEN"),
        (249, "NoteTitleSC"),
        (258, "NoteOtherSC"),
        (240, "NoteTextSC"),
    ):
        objects.append((identity, 49, ui(name, notes) if identity == 240 else ui(name)))
    raw, _, _ = fixture(objects, unity_version=UNITY)
    names = (
        "ChristmasTina_Data/resources.assets",
        "ChristmasTina_Data/resources.assets.resS",
    )
    sources = {
        names[0]: BytesIO(raw),
        names[1]: BytesIO(b"PRE" + pixels + b"OWNED RESOURCE TAIL"),
    }
    cfg = dict(
        variant=PACKAGE,
        unity_version=UNITY,
        asset_file=names[0],
        resource_files=[names[1]],
    )
    return sources, cfg


def test_same_owner_ui_and_arbitrary_bc_colors_share_exact_native_outputs(monkeypatch):
    sources, cfg = owned_group(monkeypatch)
    codec = TinaRgbaUiPhysical()
    context = NativePackageContext("en", "pl")
    index = codec.inspect(sources, cfg, context=context)
    assert len(index.members) == 8
    noops = {n: BytesIO() for n in sources}
    codec.rebuild(sources, index, {}, noops, cfg, context=context)
    assert all(noops[n].getvalue() == s.getvalue() for n, s in sources.items())
    replacements = {}
    fm = TinaUiFormat()
    fcfg = {"variant": VARIANT}
    image = TinaRgbaImage()
    for member in index.members:
        original = BytesIO()
        codec.read_member(sources, index, member.key, original, cfg, context=context)
        if member.name.endswith(".textasset"):
            fcfg = text_config(member.name)
            doc = fm.parse(original.getvalue(), fcfg)
            replacements[member.key] = BytesIO(
                fm.render(doc, {u.key: "Changed " + u.source for u in doc.units}, fcfg)
            )
        else:
            doc = image.decode(original.getvalue(), image.image_config())
            replacements[member.key] = BytesIO(
                image.encode(
                    doc,
                    {
                        doc.frames[0].frame_id: encode_rgba_png(
                            2, 2, bytes((23, 61, 117, 39)) * 4
                        )
                    },
                    image.image_config(),
                )
            )
    outputs = {n: BytesIO() for n in sources}
    codec.rebuild(sources, index, replacements, outputs, cfg, context=context)
    fresh = codec.inspect(outputs, cfg, context=context)
    assert [(m.key, m.name) for m in fresh.members] == [
        (m.key, m.name) for m in index.members
    ]
    for member in fresh.members:
        result = BytesIO()
        codec.read_member(outputs, fresh, member.key, result, cfg, context=context)
        assert result.getvalue() == replacements[member.key].getvalue()
    assert (
        outputs[cfg["resource_files"][0]]
        .getvalue()
        .startswith(sources[cfg["resource_files"][0]].getvalue())
    )


def test_direct_package_rejects_ignored_ui_context_mutation(monkeypatch):
    sources, cfg = owned_group(monkeypatch)
    codec = TinaRgbaUiPhysical()
    context = NativePackageContext("en", "pl")
    index = codec.inspect(sources, cfg, context=context)
    member = next(m for m in index.members if m.name.endswith(".textasset"))
    original = BytesIO()
    codec.read_member(sources, index, member.key, original, cfg, context=context)
    tampered = original.getvalue().replace(b"OWNED.KEY", b"OTHER.KEY")
    fm = TinaUiFormat()
    fcfg = {"variant": VARIANT}
    assert fm.parse(tampered, fcfg).units == fm.parse(original.getvalue(), fcfg).units
    with pytest.raises(GameAssetError):
        codec.rebuild(
            sources,
            index,
            {member.key: BytesIO(tampered)},
            {n: BytesIO() for n in sources},
            cfg,
            context=context,
        )


def test_opaque_note_record_is_frozen_and_other_values_edit(monkeypatch):
    body = owned_notes(monkeypatch)
    raw = ui("NoteTextSC", body)
    codec = TinaUiFormat()
    cfg = {"variant": NOTES_VARIANT}
    doc = codec.parse(raw, cfg)
    assert len(doc.units) == 1 and doc.units[0].source == "Owned"
    assert codec.render(doc, {}, cfg) == raw
    changed = codec.render(doc, {doc.units[0].key: "Changed"}, cfg)
    assert codec.parse(changed, cfg).units[0].source == "Changed"
    assert b'msgstr "malformed\n' in changed
    with pytest.raises(FormatError):
        codec.parse(raw.replace(b"malformed", b"tampered!"), cfg)


def test_aggregate_ui_target_budget_is_bounded():
    body = "\n".join(f'msgctxt "OWNED.R{i}"\nmsgstr "Owned"\n' for i in range(17))
    codec, cfg = TinaUiFormat(), {"variant": VARIANT}
    doc = codec.parse(ui(body=body), cfg)
    with pytest.raises(FormatError):
        codec.render(doc, {u.key: "X" * 65536 for u in doc.units}, cfg)


def test_sdk_canonical_ui_guard_rejects_ignored_context_key(tmp_path):
    fm = TinaUiFormat()
    archive = SerializedArchiveCodec()
    fcfg = {"variant": VARIANT}
    native = ui()
    raw, _, _ = fixture([(1, 49, native)], unity_version=UNITY)
    acfg = {"variant": SERIALIZED, "unity_version": UNITY}
    index = archive.inspect(BytesIO(raw), acfg)
    profile = profile_from_dict(
        dict(
            profile_id="owned:tina-ui",
            version="1.0.0",
            name="Owned",
            engine="Owned",
            edition="Owned",
            sources=[
                dict(
                    name="owned.assets",
                    sha256=sha256(raw).hexdigest(),
                    archive=dict(
                        codec_id=archive.codec_id, version=archive.version, config=acfg
                    ),
                    rules=[
                        dict(
                            pattern=index.members[0].name,
                            kind="dialogue",
                            codec=dict(
                                codec_id=fm.format_id, version=fm.version, config=fcfg
                            ),
                        )
                    ],
                )
            ],
        )
    )
    assets, formats = GameAssetRegistry(), FormatRegistry()
    assets.register_archive_codec(archive)
    formats.register(fm)
    work = create_workspace(
        {"owned.assets": BytesIO(raw)},
        profile,
        tmp_path / "work",
        assets,
        formats,
        context=NativePackageContext("en", "pl"),
        reserve_bytes=0,
    )
    item = work.manifest["assets"][0]
    tampered = native.replace(b"OWNED.KEY", b"OTHER.KEY")
    assert fm.parse(tampered, fcfg).units == fm.parse(native, fcfg).units
    with pytest.raises(GameAssetError):
        export_workspace(
            work.root,
            tmp_path / "rejected",
            assets,
            formats,
            document_replacements={item["document_path"]: tampered},
            reserve_bytes=0,
        )
