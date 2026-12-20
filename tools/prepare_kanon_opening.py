# SPDX-License-Identifier: GPL-3.0-only
"""Check a locally edited Kanon WebM and copy it into the ordinary patch upload folder."""

import argparse
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from scriptneko.adapters import game_patch_kanon_openings as kanon
from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.reader import hash_stream


def prepare(slot, stock, edited, directory):
    original = kanon.STOCK[slot]
    with (open_readonly(stock.parent, stock.name, prevent_changes=True) as before,
          open_readonly(edited.parent, edited.name, prevent_changes=True) as after):
        kanon.require(hash_stream(before, kanon.MAX_FILE) == {"size": original["size"], "sha256": original["sha256"]},
                      "The original Kanon film differs from the exact stock carrier")
        expected = hash_stream(after, kanon.MAX_FILE)
        with (kanon.trusted_tool(*kanon.TOOLS[0], lambda: None) as probe,
              kanon.trusted_tool(*kanon.TOOLS[1], lambda: None) as decoder,
              TemporaryDirectory(dir=directory, prefix=".kanon-opening-check-") as scratch):
            kanon.validate_movie(probe, decoder, stock, edited, Path(scratch), original, lambda: None)
        folder = directory / kanon.PREFIX.rstrip("/")
        kanon.require(folder.resolve() == folder, "The upload directory must stay inside the selected folder")
        folder.mkdir(exist_ok=True)
        destination = folder / slot
        digest = sha256()
        size = 0
        after.seek(0)
        created = False
        try:
            with destination.open("xb") as target:
                created = True
                while block := after.read(1024**2):
                    target.write(block)
                    digest.update(block)
                    size += len(block)
            kanon.require({"sha256": digest.hexdigest(), "size": size} == expected,
                          "Prepared Kanon film changed during local copy")
        except BaseException:
            if created:
                destination.unlink(missing_ok=True)
            raise
    return destination


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--list", action="store_true", help="List original carriers and qualified decoded frame windows")
    parser.add_argument("slot", nargs="?", choices=kanon.STOCK)
    parser.add_argument("stock", nargs="?", type=Path)
    parser.add_argument("edited", nargs="?", type=Path)
    parser.add_argument("directory", nargs="?", type=Path)
    args = parser.parse_args()
    if args.list:
        for name, item in kanon.STOCK.items():
            ranges = ", ".join(f"{first}–{stop - 1}" for first, stop in item["visible"])
            print(f"{name} ({item['path']}): {ranges}")
        return
    if not all((args.slot, args.stock, args.edited, args.directory)):
        parser.error("Provide a slot, exact stock file, edited WebM and existing output directory")
    try:
        original, edited, directory = (path.resolve(strict=True) for path in (args.stock, args.edited, args.directory))
        print(prepare(args.slot, original, edited, directory))
    except (GameAssetError, OSError, ValueError) as error:
        parser.exit(1, f"Could not prepare the Kanon opening: {error}\n")


if __name__ == "__main__":
    main()
