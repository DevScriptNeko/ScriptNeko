"""Owned SDK export guards for nontext AdvImportBook metadata."""

from hashlib import sha256
from io import BytesIO

import pytest

from scriptneko.sdk import GameAssetError, NativePackageContext
from scriptneko.game_assets import GameAssetRegistry, profile_from_dict
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets.workspace import create_workspace, export_workspace
from plugins.vn_unity_container.serialized import (
    SerializedArchiveCodec,
    VARIANT as ARCHIVE,
)
from plugins.vn_unity_container.tina_complete_book import TinaCompleteBook, VARIANT
from tests.test_rewrite_unity_serialized import fixture
from tests.test_tina_complete_book import owned_book


@pytest.mark.parametrize(
    "before,after", [(b"owned.book", b"other.book"), (b"owned grid", b"other grid")]
)
def test_sdk_rejects_ignored_book_or_grid_name_mutation(tmp_path, before, after):
    codec = TinaCompleteBook()
    archive = SerializedArchiveCodec()
    cfg = {"variant": VARIANT}
    native = owned_book()
    raw, _, _ = fixture(
        [(1, 114, native), (2, 1, b"owned opaque")], unity_version="2017.4.25f1"
    )
    profile = profile_from_dict(
        dict(
            profile_id="owned:tina-canonical",
            version="1.0.0",
            name="Owned",
            engine="Owned",
            edition="Owned",
            sources=[
                dict(
                    name="owned.assets",
                    sha256=sha256(raw).hexdigest(),
                    archive=dict(
                        codec_id=archive.codec_id,
                        version=archive.version,
                        config=dict(variant=ARCHIVE, unity_version="2017.4.25f1"),
                    ),
                    rules=[
                        dict(
                            pattern="*.object",
                            kind="dialogue",
                            codec=dict(
                                codec_id=codec.format_id,
                                version=codec.version,
                                config=cfg,
                            ),
                        )
                    ],
                )
            ],
        )
    )
    assets, formats = GameAssetRegistry(), FormatRegistry()
    assets.register_archive_codec(archive)
    formats.register(codec)
    # Select only the native book, leaving the opaque nonbook object outside rules.
    source = profile.sources[0]
    index = archive.inspect(BytesIO(raw), source.archive.config)
    recipe = dict(
        profile_id=profile.profile_id,
        version=profile.version,
        name="Owned",
        engine="Owned",
        edition="Owned",
        sources=[
            dict(
                name=source.name,
                sha256=source.sha256,
                archive=dict(
                    codec_id=archive.codec_id,
                    version=archive.version,
                    config=dict(source.archive.config),
                ),
                rules=[
                    dict(
                        pattern=index.members[0].name,
                        kind="dialogue",
                        codec=dict(
                            codec_id=codec.format_id, version=codec.version, config=cfg
                        ),
                    )
                ],
            )
        ],
    )
    profile = profile_from_dict(recipe)
    workspace = create_workspace(
        {"owned.assets": BytesIO(raw)},
        profile,
        tmp_path / "work",
        assets,
        formats,
        context=NativePackageContext("en", "pl"),
        reserve_bytes=0,
    )
    item = workspace.manifest["assets"][0]
    tampered = native.replace(before, after)
    assert len(tampered) == len(native) and tampered != native
    assert codec.parse(tampered, cfg).units == codec.parse(native, cfg).units
    with pytest.raises(GameAssetError):
        export_workspace(
            workspace.root,
            tmp_path / "rejected",
            assets,
            formats,
            document_replacements={item["document_path"]: tampered},
            reserve_bytes=0,
        )
    doc = codec.parse(native, cfg)
    changed = codec.render(
        doc, {doc.units[0].key: "Owned \U0001f408\\ntranslation"}, cfg
    )
    output = export_workspace(
        workspace.root,
        tmp_path / "accepted",
        assets,
        formats,
        document_replacements={item["document_path"]: changed},
        reserve_bytes=0,
    )
    assert (output.root / "owned.assets").is_file()
