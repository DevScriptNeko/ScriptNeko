"""Owned SDK export rejects ignored native fields in HCB and NeXAS."""

from hashlib import sha256
from io import BytesIO
from struct import pack

import pytest

from scriptneko.sdk import GameAssetError, NativePackageContext
from scriptneko.game_assets import GameAssetRegistry, profile_from_dict
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets.workspace import create_workspace, export_workspace
from plugins.vn_fvp_plain.bin import FvpBin, CONFIG as BIN
from plugins.vn_fvp_plain.hcb_paired import HcbPaired
from plugins.vn_fvp_plain.hcb_complete import HcbNativeMessages
from plugins.vn_nexas.archive import NexasPac4, VARIANT as PAC
from plugins.vn_nexas.controlled import NexasControlledDialogue, VARIANT as CONTROLLED
from tests.test_fvp_hcb_bin import build_hcb
from tests.test_fvp_hcb_native import fixture as native_fixture
from tests.test_nexas_native import script, pac


def bin_file(member):
    name = b"owned.hcb\0"
    offset = 8 + 12 + len(name)
    return pack("<IIIII", 1, len(name), 0, offset, len(member)) + name + member


def verify_guard(tmp_path, archive, acfg, codec, cfg, original, changed, raw):
    before = codec.parse(original, cfg)
    assert changed != original and codec.parse(changed, cfg).units == before.units
    assets, formats = GameAssetRegistry(), FormatRegistry()
    assets.register_archive_codec(archive)
    formats.register(codec)
    index = archive.inspect(BytesIO(raw), acfg)
    profile = profile_from_dict(
        dict(
            profile_id="owned:canonical-literal",
            version="1.0.0",
            name="Owned",
            engine="Owned",
            edition="Owned",
            sources=[
                dict(
                    name="owned.native",
                    sha256=sha256(raw).hexdigest(),
                    archive=dict(
                        codec_id=archive.codec_id, version=archive.version, config=acfg
                    ),
                    rules=[
                        dict(
                            pattern=index.members[0].name,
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
    workspace = create_workspace(
        {"owned.native": BytesIO(raw)},
        profile,
        tmp_path / "work",
        assets,
        formats,
        context=NativePackageContext("en", "pl"),
        reserve_bytes=0,
    )
    item = workspace.manifest["assets"][0]
    with pytest.raises(GameAssetError):
        export_workspace(
            workspace.root,
            tmp_path / "rejected",
            assets,
            formats,
            document_replacements={item["document_path"]: changed},
            reserve_bytes=0,
        )
    target = {u.key: u.source.replace("Owned", "New") for u in before.units}
    legitimate = codec.render(before, target, cfg)
    accepted = export_workspace(
        workspace.root,
        tmp_path / "accepted",
        assets,
        formats,
        document_replacements={item["document_path"]: legitimate},
        reserve_bytes=0,
    )
    assert (accepted.root / "owned.native").is_file()


@pytest.mark.parametrize("mode", ["paired", "native"])
def test_hcb_ignored_function_argument_count_cannot_be_replaced(
    tmp_path, monkeypatch, mode
):
    if mode == "paired":
        original, cfg, _, _ = build_hcb()
        codec = HcbPaired()
    else:
        original, cfg, _, _ = native_fixture(monkeypatch)
        codec = HcbNativeMessages()
    changed = bytearray(original)
    # The projected rows ignore the called handler's function argument count.
    changed[cfg["first_call"] + 1] ^= 1
    verify_guard(
        tmp_path,
        FvpBin(),
        BIN,
        codec,
        cfg,
        original,
        bytes(changed),
        bin_file(original),
    )


def test_nexas_ignored_native_property_cannot_be_replaced(tmp_path):
    original = script(b"@v12345678Owned text")
    changed = original.replace(b"Owned property\0", b"Other property\0")
    verify_guard(
        tmp_path,
        NexasPac4(),
        dict(variant=PAC, projection="script"),
        NexasControlledDialogue(),
        dict(variant=CONTROLLED),
        original,
        changed,
        pac(((b"Owned.bin", original, True),)),
    )
