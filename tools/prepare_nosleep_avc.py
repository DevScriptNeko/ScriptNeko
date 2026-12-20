# SPDX-License-Identifier: GPL-3.0-only
"""Package a locally authored, qualified No Sleep AVC group without contacting any service."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from struct import pack
import subprocess

from scriptneko.adapters import game_patch_nosleep_avc as avc
from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.reader import hash_stream


FFPROBE_SHA256 = "54b944d6095c4588d7548424d7acd5118390a9d4f01b1c92f841547fc9a7429c"


def read_donor(probe, path, spans):
    with open_readonly(path.parent, path.name, prevent_changes=True) as stream:
        stream.seek(0, 2)
        size = stream.tell()
        avc.require(0 < size <= 2 * sum(length for _, length in spans), "Donor exceeds its stock group byte budget")
        fields = ("stream=codec_name,codec_tag_string,profile,has_b_frames,time_base,width,height,pix_fmt:"
                  "packet=pts,dts,duration,pos,size,data_hash")
        raw = subprocess.check_output([
            probe, "-v", "error", "-protocol_whitelist", "file", "-f", "mov", "-read_intervals", f"%+#{len(spans)+1}",
            "-show_streams", "-show_packets",
            "-show_entries", fields, "-show_data_hash", "sha256", "-of", "json", "-i", path,
        ], timeout=30)
        avc.require(len(raw) <= 64 * 1024, "Prepared MP4 has an excessive packet table")
        trace = json.loads(raw)
        expected = ("h264", "avc1", "Main", 0, "1/30000", 1920, 1080, "yuv420p")
        streams, packets = trace["streams"], trace["packets"]
        avc.require(len(streams) == 1 and len(packets) == len(spans), "A donor must contain one video track of the exact registered sample count")
        actual = tuple(streams[0][key] for key in ("codec_name", "codec_tag_string", "profile", "has_b_frames",
                                                   "time_base", "width", "height", "pix_fmt"))
        avc.require(actual == expected, "Donor AVC track does not match the captured geometry and cadence")
        for index, row in enumerate(packets):
            offset, extent = int(row["pos"]), int(row["size"])
            avc.require((row["pts"], row["dts"], row["duration"]) == (index * 1000, index * 1000, 1000)
                        and 0 <= offset < offset + extent <= size, "Donor has inconsistent AVC clocks or extents")
            stream.seek(offset)
            body = stream.read(extent)
            avc.require(len(body) == extent and row["data_hash"] == "SHA256:" + sha256(body).hexdigest(),
                        "Donor MP4 changed before its packets were read")
            units = avc.access_units(body)
            yield b"".join(pack(">I", len(nal)) + nal for nal in units if nal[0] & 31 != 6)


def pack_groups(probe, slot, groups, *, catalog=None):
    qualified = (catalog or avc.STOCK)[slot][3]
    avc.require(1 <= len(groups) <= len(qualified) and set(groups) <= set(qualified), "Unknown or duplicate donor group")
    payload = bytearray(avc.MAGIC + pack(">I", len(groups)))
    for first, path in sorted(groups.items()):
        payload.extend(pack(">I", first))
        for packet in read_donor(probe, path, qualified[first]):
            payload.extend(pack(">I", len(packet)) + packet)
    tuple(avc.prepared_groups(payload, qualified))
    return bytes(payload)


def extract_group(slot, carrier, first, *, catalog=None):
    _, size, digest, groups = (catalog or avc.STOCK)[slot]
    avc.require(first in groups, "Select a qualified stock group")
    annex_b = bytearray()
    with open_readonly(carrier.parent, carrier.name, prevent_changes=True) as source:
        avc.require(hash_stream(source, size) == {"size": size, "sha256": digest},
                    "The movie original does not match this exact slot")
        for offset, length in groups[first]:
            source.seek(offset)
            body = source.read(length)
            avc.require(len(body) == length, "Stock AVC sample is truncated")
            for nalu in avc.access_units(body):
                annex_b.extend(b"\x00\x00\x00\x01" + nalu)
    return bytes(annex_b)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--list", action="store_true", help="List exact movie slots and accepted group start frames")
    scopes = parser.add_mutually_exclusive_group()
    scopes.add_argument("--cumulative-finales", action="store_true",
                        help="Use the finalized subtitle windows and the qualified in-scene title window")
    scopes.add_argument("--additional-finales", action="store_true",
                        help="Use the separately qualified additional finale variants")
    scopes.add_argument("--finale-en-en", action="store_true",
                        help="Use the optional English finale subtitle and title movie catalogue")
    scopes.add_argument("--title-movies", action="store_true",
                        help="Use the optional English title movie recipe group catalogue")
    parser.add_argument("--ffprobe", type=Path, help="Path to the approved local FFprobe executable")
    parser.add_argument("--group", nargs=2, action="append", metavar=("FIRST_FRAME", "DONOR_MP4"))
    parser.add_argument("--stock-file", type=Path, help="Extract one qualified group from this exact stock carrier")
    parser.add_argument("--first-frame", type=int, help="Start frame for extraction")
    parser.add_argument("slot", choices=avc.EXTRA_CATALOG, nargs="?")
    parser.add_argument("directory", type=Path, nargs="?", help="Existing directory for the patch upload folder")
    args = parser.parse_args()
    catalog = avc.stock_for(dict(zip(("profile_id", "version"), avc.FINALE_PROFILE))) if args.finale_en_en else (
        avc.TITLE_STOCK if args.title_movies else avc.STOCK)
    if args.additional_finales:
        catalog = avc.EXTRA_CATALOG
    if args.cumulative_finales:
        catalog = avc.UNION_CATALOG
    if args.list:
        for slot, (relative, _, _, groups) in catalog.items():
            print(f"{slot}: frames {', '.join(map(str, groups))} ({relative})")
        return
    if not args.slot or not args.directory:
        parser.error("Select a slot and existing output directory")
    try:
        parent = args.directory.resolve(strict=True)
        if args.stock_file is not None:
            avc.require(args.first_frame is not None and not args.group and not args.ffprobe,
                        "Provide only the stock file and start frame for extraction")
            carrier = args.stock_file.resolve(strict=True)
            raw = extract_group(args.slot, carrier, args.first_frame, catalog=catalog)
            output = parent / f"{args.slot}-{args.first_frame}.h264"
            with output.open("xb") as file:
                file.write(raw)
            print(output)
            return
        avc.require(args.ffprobe and args.group and args.first_frame is None,
                    "Provide an approved FFprobe and the encoded donor groups for packing")
        probe = args.ffprobe.resolve(strict=True)
        groups = {int(first): Path(filename).resolve(strict=True) for first, filename in args.group}
        avc.require(len(groups) == len(args.group), "Donor group start repeated")
        with open_readonly(probe.parent, probe.name, prevent_changes=True) as source:
            avc.require(hash_stream(source, 128 * 1024**2)["sha256"] == FFPROBE_SHA256,
                        "FFprobe differs from the approved local binary")
            body = pack_groups(probe, args.slot, groups, catalog=catalog)
        folder = parent / avc.PREFIX
        avc.require(folder.resolve() == folder, "The patch upload directory cannot be redirected")
        folder.mkdir(exist_ok=True)
        output = folder / (args.slot + ".nsavc")
        with output.open("xb") as file:
            file.write(body)
        print(output)
    except (GameAssetError, KeyError, OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"Could not prepare No Sleep AVC: {error}\n")


if __name__ == "__main__":
    main()
