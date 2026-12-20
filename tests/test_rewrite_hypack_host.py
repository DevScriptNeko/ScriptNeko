"""GPL-3.0-only. Public host with entirely generated HyPack/PNG bytes."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from plugins.vn_hypack.plugin import setup
from plugins.vn_hypack.archive import CONFIG
from scriptneko.sdk import (PluginContext, GameProfile, GameSource, GameAssetRule, CodecRef,
    NativePackageContext, decode_png_rgba, encode_rgba_png)
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets.workspace import create_workspace, export_workspace
from scriptneko.game_patches.delta import encode, decode
from tests.test_rewrite_hypack import fixture


class HyPackHostTests(unittest.TestCase):
    def test_generated_native_host_noop_pixel_export_reimport_and_delta(self):
        context = PluginContext("vn_hypack")
        setup(context)
        assets, formats = GameAssetRegistry(), FormatRegistry()
        for codec in context.archive_codecs.values(): assets.register_archive_codec(codec)
        for codec in context.image_codecs.values(): assets.register_image_codec(codec)
        pixels = b"\x10\x20\x30\xff" * 4
        png = encode_rgba_png(2, 2, pixels)
        raw = fixture([("owned.png", png, 0), ("opaque.bin", b"opaque compressed bytes", 2)])
        def profile(digest):
            return GameProfile("owned:hypack-host", "1.0.0", "Owned fixture", "HyPack", "Generated only",
                (GameSource("Game.pak", CodecRef("vn_hypack:hypack", "1.0.0", dict(CONFIG)),
                    (GameAssetRule("owned.png", "image", CodecRef("vn_hypack:raster", "1.0.0", {"format": "png"})),), digest),))
        with tempfile.TemporaryDirectory(prefix="owned-hypack-host-") as temporary, patch("socket.create_connection", side_effect=AssertionError("No network")), patch("requests.sessions.Session.request", side_effect=AssertionError("No providers")):
            root = Path(temporary)
            imported = create_workspace({"Game.pak": BytesIO(raw)}, profile(sha256(raw).hexdigest()), root / "work", assets, formats,
                context=NativePackageContext("und", "und"), reserve_bytes=0)
            self.assertEqual(len(imported.manifest["assets"]), 1)
            noop = export_workspace(imported.root, root / "noop", assets, formats, reserve_bytes=0)
            self.assertEqual((noop.root / "Game.pak").read_bytes(), raw)
            frame = imported.manifest["assets"][0]["frames"][0]
            width, height, actual = decode_png_rgba((imported.root / frame["image_path"]).read_bytes())
            changed = bytes([actual[0] ^ 1]) + actual[1:]
            exported = export_workspace(imported.root, root / "changed", assets, formats,
                image_replacements={frame["image_path"]: encode_rgba_png(width, height, changed)}, reserve_bytes=0)
            built = (exported.root / "Game.pak").read_bytes()
            fresh = create_workspace({"Game.pak": BytesIO(built)}, profile(sha256(built).hexdigest()), root / "reimport", assets, formats,
                context=NativePackageContext("und", "und"), reserve_bytes=0)
            current = fresh.manifest["assets"][0]["frames"][0]
            self.assertEqual(decode_png_rgba((fresh.root / current["image_path"]).read_bytes())[2], changed)
            delta, applied = BytesIO(), BytesIO()
            encode(BytesIO(raw), BytesIO(built), delta, original_size=len(raw), output_size=len(built))
            decode(BytesIO(raw), BytesIO(delta.getvalue()), applied, original_size=len(raw), output_size=len(built))
            self.assertEqual(applied.getvalue(), built)


if __name__ == "__main__": unittest.main()
