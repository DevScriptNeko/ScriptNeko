# SPDX-License-Identifier: GPL-3.0-only
"""Validate one exact Fatal Twelve EN opening and merge it with a sealed SDK archive."""
from contextlib import ExitStack, contextmanager
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
import json

from scriptneko.game_assets.plugins import _scope
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.fatal_twelve_jpeg_stock import PROFILE as JPEG_PROFILE, PROFILE_UI
from scriptneko.game_patches.reader import hash_stream
from scriptneko.sdk import GameAssetError

from .game_patch_cinderella_compact import checked_copy, evidence
from .game_patch_kanon_openings import trace, trusted_tool
from .game_patch_webm import EBML, SEGMENT, INFO, TRACKS, CLUSTER, SEEK, CUES, TAGS, VOID, elements, fields, raw


PROFILE = ("profile_fatal_twelve_english:steam-windows-prepared-en-opening", "1.2.0")
SIX_PROFILE = ('profile_fatal_twelve_english:steam-windows-six-prepared-movies', '1.3.0')
TAG = "scriptneko-fatal-en-opening/OP.mkv"
LOCALE = "game/tl.rpa"
SYSTEM = "game/system.rpa"
MEMBER = "tl/english/movies/OP.mkv"
MEMBER_SHA256 = "791231a0ce97690dd4db008e0730cfd9911ab8159c72194ffd0dd713886b81ae"
MAX_MEMBER = 80 * 1024**2
MAX_LOCALE = 180 * 1024**2
PINS = {
    LOCALE: {"size": 88_704_897, "sha256": "124e950280bbeb38fb38922c9af7b75b53ee0df23d327f9f13d32fd1f91aad16"},
    SYSTEM: {"size": 234_283_432, "sha256": "7b9e8d8164105dc597d6fd7b4c2d9ea0edcaf6b2f5f89e8f8ce36e033f04c7c7"},
}
FORMAT = {"variant": "rpa-3.0-python2-single-segment-v1"}
TOOLS = (
    ("SCRIPTNEKO_FATAL_EN_TRUSTED_FFPROBE", "54b944d6095c4588d7548424d7acd5118390a9d4f01b1c92f841547fc9a7429c"),
    ("SCRIPTNEKO_FATAL_EN_TRUSTED_FFMPEG", "1a65d5b0b10d8d9a81d2824a3538046a40ed3607c906b335a166add87613f705"),
)
PRESERVED = 2819
FRAME_COUNT = 3057
AUDIO_COUNT = 6144
DURATION = "102.002000"


def require(condition, message, code="invalid"):
    if not condition:
        raise GameAssetError(code, message)


def select_upload(plan, extras):
    choices = [row for row in extras if row["path"].split("/", 1)[0].casefold() == TAG.split("/")[0]]
    if not choices:
        return None
    require(len(choices) == 1 and choices[0]["path"] == TAG,
            "Upload a single prepared Fatal Twelve English opening", "conflict")
    pins = {row["name"]: evidence(row) for row in plan["files"] if row["name"] == row["path"]}
    require(all(pins.get(name) == pin for name, pin in PINS.items()),
            "Capture the exact English Fatal Twelve translation and system originals", "lineage")
    answer, = choices
    require(0 < answer["size"] <= MAX_MEMBER, "Fatal Twelve opening exceeds its bounded movie size", "limit")
    return answer


def unprotected_matroska(path, *, doc_type=b"matroska", video_id=b"V_VP8"):
    """Admit one bounded, unlaced Matroska document with two clear tracks."""
    with path.open("rb") as stream:
        header, segment = tuple(elements(stream, 0, path.stat().st_size, 2))
        require(header.key == EBML and segment.key == SEGMENT, "Expected one Matroska document and segment")
        properties = fields(stream, header, {0x4282}, {0x4286, 0x42F7, 0x42F2, 0x42F3, 0x4287, 0x4285})
        require(raw(stream, properties[0x4282], 16) == doc_type, "Expected the exact Matroska or WebM document type")
        tracks = []
        for item in elements(stream, segment.data_start, segment.end, 12_000):
            require(item.key in (SEEK, VOID, INFO, TRACKS, CLUSTER, TAGS, CUES),
                    "Unexpected Matroska top-level object")
            if item.key == TRACKS:
                tracks.append(item)
            if item.key == CLUSTER:
                for block in elements(stream, item.data_start, item.end, 40_000):
                    require(block.key in (VOID, 0xBF, 0xE7, 0xA3), "Unexpected Matroska cluster element")
                    if block.key == 0xA3:
                        stream.seek(block.data_start)
                        prefix = stream.read(4)
                        require(len(prefix) == 4 and prefix[0] in (0x81, 0x82) and prefix[3] & 0x06 == 0,
                                "Unexpected laced or foreign Matroska packet")
        require(len(tracks) == 1, "Expected exactly one Matroska track table")
        track, = tracks
        entries = [row for row in elements(stream, track.data_start, track.end, 4) if row.key not in (VOID, 0xBF)]
        require(len(entries) == 2 and all(entry.key == 0xAE for entry in entries),
                "Expected two clear Matroska track definitions")
        media = {0x83, 0x86, 0x88, 0x9c, 0xd7, 0xe0, 0xe1, 0x536e, 0x55ee, 0x63a2, 0x73c5, 0x22b59c, 0x23e383}
        for entry, expected in zip(entries, (video_id, b"A_VORBIS"), strict=True):
            children = [item for item in elements(stream, entry.data_start, entry.end, 25)
                        if item.key not in (VOID, 0xBF)]
            inventory = {item.key: item for item in children}
            require(0x86 in inventory and set(inventory) <= media and len(inventory) == len(children),
                    "Matroska track uses unqualified or duplicate properties")
            require(raw(stream, inventory[0x86], 16) == expected, "Matroska track encoding changed")


def probe(tool, path, out, check):
    commands = ("-v", "error", "-max_alloc", "67108864", "-protocol_whitelist", "file", "-f", "matroska",
                "-show_format", "-show_streams", "-show_chapters", "-show_packets", "-show_data_hash", "sha256",
                "-of", "json", "-i", path)
    return json.loads(trace(tool, commands, out, check))


def frames(tool, path, out, check):
    commands = ("-v", "error", "-nostdin", "-xerror", "-err_detect", "explode", "-max_alloc", "67108864",
                "-protocol_whitelist", "file", "-f", "matroska", "-threads", "2", "-copyts", "-i", path,
                "-map", "0:v:0", "-an", "-fps_mode", "passthrough", "-enc_time_base:v", "demux",
                "-threads:v", "1", "-f", "framehash", "-hash", "sha256", "-")
    lines = trace(tool, commands, out, check).splitlines()
    return [tuple(part.strip() for part in line.split(b",")) for line in lines if line and not line.startswith(b"#")]


def tags_same(before, after, generated):
    def tags(row):
        source = row.get("tags", {})
        result = {name.casefold(): val for name, val in source.items()}
        require(len(result) == len(source), "Matroska tags contain ambiguous casing")
        return {name: val for name, val in result.items() if name not in generated}

    a, b = tags(before), tags(after)
    require(a.keys() == b.keys(), "Matroska descriptive tags changed")
    for name, value in a.items():
        if name == "creation_time":
            equivalent = datetime.fromisoformat(value.replace("Z", "+00:00")) == datetime.fromisoformat(
                b[name].replace("Z", "+00:00"))
        else:
            equivalent = value == b[name]
        require(equivalent, "Matroska descriptive metadata changed")


def fields_equal(a, b, properties):
    return all(a.get(key) == b.get(key) for key in properties)


def verify_movie(tools, original, replacement, room, check):
    unprotected_matroska(original)
    unprotected_matroska(replacement)
    ffprobe, decoder = tools
    a, b = (probe(ffprobe, path, room / name, check) for path, name in
            ((original, "stock.json"), (replacement, "prepared.json")))
    require(a.get("chapters") == b.get("chapters") == [] and len(a["streams"]) == len(b["streams"]) == 2,
            "Matroska chapter or stream topology changed")
    require(fields_equal(a["format"], b["format"], ("format_name", "start_time", "duration", "nb_streams"))
            and a["format"]["duration"] == DURATION, "Matroska timing changed")
    tags_same(a["format"], b["format"], {"encoder"})
    require([stream["codec_name"] for stream in a["streams"]] == ["vp8", "vorbis"],
            "The exact stock VP8 and Vorbis streams are unavailable")
    geometry = ("codec_name", "codec_type", "index", "start_pts", "time_base", "r_frame_rate", "avg_frame_rate",
                "width", "height", "pix_fmt", "sample_aspect_ratio", "display_aspect_ratio", "color_range",
                "color_space", "color_transfer", "color_primaries", "chroma_location", "disposition")
    sound = ("codec_name", "codec_type", "index", "start_pts", "time_base", "sample_rate", "channels",
             "channel_layout", "extradata_hash", "extradata_size", "disposition")
    for x, y, keys in zip(a["streams"], b["streams"], (geometry, sound), strict=True):
        require(fields_equal(x, y, keys), "Matroska stream properties changed")
        tags_same(x, y, {"encoder", "duration"})
    clocks = ("pts", "dts", "duration")
    for stream, number in enumerate((FRAME_COUNT, AUDIO_COUNT)):
        before, after = ([row for row in value["packets"] if row["stream_index"] == stream] for value in (a, b))
        require(len(before) == len(after) == number, "Matroska packet count changed")
        for idx, (x, y) in enumerate(zip(before, after, strict=True)):
            check()
            require(fields_equal(x, y, clocks), "Matroska packet clock changed")
            if stream == 1 or idx < PRESERVED:
                require(fields_equal(x, y, ("flags", "size", "data_hash")),
                        "Compressed audio or untouched video packets changed")
    before, after = (frames(decoder, path, room / name, check) for path, name in
                     ((original, "stock.frames"), (replacement, "prepared.frames")))
    require(len(before) == len(after) == FRAME_COUNT and before[:PRESERVED] == after[:PRESERVED]
            and all(len(x) == len(y) == 6 and x[:-1] == y[:-1] for x, y in zip(before, after, strict=True))
            and before[PRESERVED:] != after[PRESERVED:],
            "The bounded edit must preserve the existing frames and change pixels only in the last run")


def movie_row(index):
    matches = [member for member in index.members if member.name == MEMBER and 0 < member.size <= MAX_MEMBER]
    require(len(matches) == 1, "Expected one qualified archived Fatal Twelve English movie", "lineage")
    return matches[0]


@contextmanager
def prepare(runtime, profile, plan, outputs, originals, extras, scratch, check):
    selected = select_upload(plan, extras)
    if selected is None:
        yield outputs, extras
        return
    require((profile["profile_id"], profile["version"]) in (PROFILE, SIX_PROFILE, JPEG_PROFILE, PROFILE_UI),
            "Select the exact Fatal Twelve English opening recipe", "lineage")
    matching = [row for row in outputs if row["name"] == LOCALE]
    require(len(matching) == 1 and set(PINS) <= originals.keys(),
            "The shared movie requires one sealed native SDK export", "lineage")
    native, = matching
    with TemporaryDirectory(dir=scratch, prefix="sn-fatal-en-shared-movie-") as directory, ExitStack() as close:
        root = Path(directory)
        tools = tuple(close.enter_context(trusted_tool(name, pin, check)) for name, pin in TOOLS)
        copy_path, before, candidate, delivery = (root / filename for filename in
            ("sdk.rpa", "native.mkv", "prepared.mkv", "merged.rpa"))
        checked_copy(selected["source"], candidate, evidence(selected), MAX_MEMBER, check, code="upload_changed")
        checked_copy(native["path"], copy_path, evidence(native), MAX_LOCALE, check)
        with runtime.plugins.operation("vn_renpy_container", invocation=_scope()) as session:
            archive = session.archive_codecs["vn_renpy_container:rpa3-py2"]
            original = Path(originals[LOCALE])
            with open_readonly(original.parent, original.name, prevent_changes=True, writable_parents=True) as stock:
                require(hash_stream(stock, PINS[LOCALE]["size"], check) == PINS[LOCALE],
                        "The captured Fatal Twelve stock archive changed", "source_changed")
                stock.seek(0)
                index = archive.inspect(stock, FORMAT)
                stock_member = movie_row(index)
                with before.open("xb") as output:
                    archive.read_member(stock, index, stock_member.key, output, FORMAT)
            require(before.stat().st_size == stock_member.size, "Original movie length changed", "source_changed")
            with before.open("rb") as stream:
                require(hash_stream(stream, MAX_MEMBER, check)["sha256"] == MEMBER_SHA256,
                        "Original localized movie bytes changed", "source_changed")
            try:
                verify_movie(tools, before, candidate, root, check)
            except GameAssetError:
                raise
            except (OSError, ValueError, TypeError, KeyError) as error:
                raise GameAssetError("invalid", "Prepared Fatal Twelve movie failed bounded native validation") from error
            with copy_path.open("rb") as sdk, candidate.open("rb") as movie:
                sdk_index = archive.inspect(sdk, FORMAT)
                native_movie = movie_row(sdk_index)
                pending = root / "sdk-original-movie.mkv"
                with pending.open("xb") as output:
                    archive.read_member(sdk, sdk_index, native_movie.key, output, FORMAT)
                with pending.open("rb") as stream:
                    require(hash_stream(stream, MAX_MEMBER, check)["sha256"] == MEMBER_SHA256,
                            "The sealed SDK export already changed the movie", "conflict")
                with delivery.open("xb") as output:
                    archive.rebuild(sdk, sdk_index, {native_movie.key: movie}, output, FORMAT)
            with delivery.open("rb") as ship:
                index = archive.inspect(ship, FORMAT)
                finished_movie = movie_row(index)
                require({row.name for row in index.members} == {row.name for row in sdk_index.members},
                        "The release archive changed the original member inventory")
                delivered = root / "delivered.mkv"
                with delivered.open("xb") as output:
                    archive.read_member(ship, index, finished_movie.key, output, FORMAT)
                with delivered.open("rb") as stream:
                    require(hash_stream(stream, MAX_MEMBER, check) == evidence(selected),
                            "The installed movie member changed while building the archive")
                ship.seek(0)
                fingerprint = hash_stream(ship, MAX_LOCALE + MAX_MEMBER, check)
        yield ([{**row, "path": delivery, **fingerprint} if row is native else row for row in outputs],
               [row for row in extras if row is not selected])


@contextmanager
def prepare_after(runtime, existing, prior, profile, plan, outputs, originals, extras, scratch, check):
    with existing(runtime, prior, profile, plan, outputs, originals, extras, scratch, check) as (base, remaining):
        with prepare(runtime, profile, plan, base, originals, remaining, scratch, check) as result:
            yield result
