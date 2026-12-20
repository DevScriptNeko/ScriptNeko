# SPDX-License-Identifier: GPL-3.0-only
"""Guard user-prepared ASF movies for the exact stock Iwaihime Steam build."""

from contextlib import ExitStack, contextmanager
from pathlib import Path
from shutil import disk_usage
from tempfile import TemporaryDirectory

from scriptneko.sdk import GameAssetError
from .game_patch_cinderella_compact import checked_copy
from .game_patch_root_letter_wmv import packet_trace, trusted_tool
from .game_patch_seven_days_guard import decoded_presentation_clock, playback, split


PROFILE = ("profile_iwaihime:windows-steam-dialogue-xtx-launcher-movies-v6", "1.6.0")
PREFIX = "scriptneko-iwaihime"
MAX_MOVIE = 256 * 1024**2
TOOLS = (
    ("SCRIPTNEKO_IWAIHIME_FFPROBE", "54b944d6095c4588d7548424d7acd5118390a9d4f01b1c92f841547fc9a7429c"),
    ("SCRIPTNEKO_IWAIHIME_FFMPEG", "1a65d5b0b10d8d9a81d2824a3538046a40ed3607c906b335a166add87613f705"),
)
MOVIES = {
    "000e0.drt": (105493495, "4f263625b0e6ea23e08d9e585cbef0900466a39131ea1d3f6b9b82b9c3441b8b"),
    "000e1.drt": (87947557, "c3aee2451add501057c90144068ca0747f5332c3af338dd62d92229c636f7fdd"),
    "000j0.drt": (105455890, "5833e4af1b17de50e9864538e752336dc9b48e22245bcca8428256f7d450532b"),
    "000j1.drt": (88361267, "5527f85a7943b29f869ea2d80333b30514603947afd6664fd0760ffb0eb6ff4d"),
    "001e0.drt": (106546575, "a057b6351883a8e043f47247b6262474f479dda50acced651d186ebd839139d9"),
    "001e1.drt": (87778312, "51ebcdcd59112f9313bec9215adc45d4299155f87fe049729bbbaa1f2cb3d149"),
    "001j0.drt": (105512305, "dfee3c9f94fb78dd30ebf09d7121d0750b890d73dafe88ef37fa061eef819faa"),
    "001j1.drt": (88436487, "b1a707e732f45e133f8f7e6e2e0648d6f2db6ef7b01eea6f4c50ab7ff6c516f3"),
}
NATIVE = {"data/movie/" + name: {"size": fields[0], "sha256": fields[1]} for name, fields in MOVIES.items()}
UPLOAD = {PREFIX + "/" + name: "data/movie/" + name for name in MOVIES}


def require(condition, message, code="invalid"):
    if not condition:
        raise GameAssetError(code, message)


def selections(plan, extras):
    requested = [row for row in extras if row["path"].split("/", 1)[0].casefold() == PREFIX]
    if not requested:
        return {}
    require(len({row["path"] for row in requested}) == len(requested) and all(row["path"] in UPLOAD for row in requested),
            "Select unique Iwaihime prepared movie paths", "conflict")
    require(all(0 < row["size"] <= MAX_MOVIE for row in requested), "An Iwaihime prepared clip exceeds the size limit", "limit")
    pins = {row["name"]: {key: row[key] for key in ("size", "sha256")} for row in plan["files"] if row["name"] == row["path"]}
    selected = {UPLOAD[row["path"]]: row for row in requested}
    require(all(pins.get(name) == NATIVE[name] for name in selected), "Capture exact stock Iwaihime movie sources", "lineage")
    return selected


def guard(stock, candidate, name, root, tools, check):
    duration = playback(stock)
    require(0 < duration < 150 * 10_000_000 and playback(candidate) == duration,
            "The native Iwaihime ASF playback duration changed")
    probe, decoder = tools
    old, old_packets = split(*packet_trace(probe, stock, root / "old.json", check))
    new, new_packets = split(*packet_trace(probe, candidate, root / "new.json", check))
    picture_keys = ("codec_name", "codec_tag_string", "width", "height", "pix_fmt", "start_pts", "time_base")
    audio_keys = ("codec_name", "codec_tag_string", "sample_rate", "channels", "channel_layout", "start_pts", "time_base", "extradata_hash")
    expected = (1920, 1080) if name.endswith("0.drt") else (1280, 720)
    require((new["video"]["width"], new["video"]["height"]) == expected and new["video"]["codec_name"] == "wmv3"
            and all(old["video"].get(key) == new["video"].get(key) for key in picture_keys), "Native WMV3 picture layout changed")
    require(new["audio"]["codec_name"] == "wmapro" and all(old["audio"].get(key) == new["audio"].get(key) for key in audio_keys)
            and old_packets["audio"] == new_packets["audio"], "Native WMA Pro packets or metadata changed")
    before, after = ([(row.get("pts"), row.get("dts")) for row in entries["video"]] for entries in (old_packets, new_packets))
    require(before == after and 0 < len(after) <= 4500 and all(type(pts) is int and pts == dts for pts, dts in after),
            "The Iwaihime WMV3 packet clocks changed")
    require([row["data_hash"] for row in old_packets["video"]] != [row["data_hash"] for row in new_packets["video"]],
            "There is no prepared picture change")
    decoded = decoded_presentation_clock(decoder, candidate, root / "decode.log", check)
    require(decoded == [pts for pts, _ in after], "The native decoded Iwaihime WMV3 timeline changed")
    return {"frames": len(decoded), "exact_audio_packets": len(new_packets["audio"]), "exact_duration": duration}


@contextmanager
def prepare(profile, plan, outputs, originals, extras, scratch, check):
    chosen = selections(plan, extras)
    if not chosen:
        yield outputs, extras
        return
    require((profile["profile_id"], profile["version"]) == PROFILE, "Select the exact Iwaihime movie profile", "lineage")
    available = {row["name"]: row for row in outputs}
    require(all(name in originals and name in available and all(available[name].get(key) == value
                for key, value in NATIVE[name].items()) for name in chosen), "A prepared movie conflicts with native export", "conflict")
    required = sum(row["size"] for row in chosen.values()) + max(NATIVE[name]["size"] for name in chosen) + 64 * 1024**2
    require(disk_usage(scratch).free > required, "Insufficient space for the Iwaihime native media check", "limit")
    with TemporaryDirectory(dir=scratch, prefix="sn-iwaihime-native-asf-") as folder, ExitStack() as stack:
        root = Path(folder)
        tools = tuple(stack.enter_context(trusted_tool(spec, check)) for spec in TOOLS)
        edited = {}
        for number, (name, row) in enumerate(chosen.items()):
            room = root / str(number)
            room.mkdir()
            stock, prepared = room / "stock.drt", room / "prepared.drt"
            expected = {key: row[key] for key in ("size", "sha256")}
            require(expected != NATIVE[name], "The captured movie has no edits")
            checked_copy(originals[name], stock, NATIVE[name], NATIVE[name]["size"], check, code="source_changed")
            checked_copy(row["source"], prepared, expected, MAX_MOVIE, check, code="upload_changed")
            guard(stock, prepared, name, room, tools, check)
            stock.unlink()
            edited[name] = dict(available[name], path=prepared, **expected)
        yield ([edited.get(row["name"], row) for row in outputs], [row for row in extras if row["path"] not in UPLOAD])
