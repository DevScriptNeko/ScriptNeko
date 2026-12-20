# SPDX-License-Identifier: GPL-3.0-only
"""Private local post-export transaction for authored Ward MP4 picture edits."""
from hashlib import file_digest, sha256
from io import BytesIO
import json
from pathlib import Path
from shutil import copyfileobj
from struct import pack, unpack_from
import subprocess
from tempfile import TemporaryDirectory

CONFIG = {"variant": "serialized-v17-v21-v22-windows-little-v1", "unity_version": "5.6.4p4"}
ASSET_NAME = "resources.assets"
MEDIA_NAME = "resources.resource"
ASSET_LIMIT = 384 * 1024**2
MEDIA_LIMIT = 2 * 1024**3
CLIP_LIMIT = 256 * 1024**2
PACKET_LIMIT = 20_000
MEDIA_BYTES = 419_081_905
MEDIA_SHA256 = "017223157e5710d6d4ce39c0a064ebeac1711c5fee47b6026293f045f6007eae"
CLIP_OBJECTS = {
    2255: "c4f64fa29cbd89582a752b408be69473e642de91a6c10481db74011cac738be2",
    2256: "8ca41deb7f0684a97c17a2d04b2645eeec48d67c78a8b57edd80cc8f6ef82c6a",
    2257: "32d8c088ae159a7e6076fb6ffa29e707b4edf28728a71debe8b16e23ca4e9724",
    2258: "cbf4f01e74527358832bf3e07669b400b45a51f01f9cae0c1f478a41473b0574",
}


class WardVideoError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise WardVideoError(message)


def digest(path):
    with path.open("rb") as source:
        return file_digest(source, "sha256").hexdigest()


def boxes(path):
    """Check the simple native MP4 top-level framing without loading mdat."""
    limit = path.stat().st_size
    require(64 <= limit <= CLIP_LIMIT, "MP4 exceeds its bounded input range")
    seen, offset = {}, 0
    with path.open("rb") as source:
        while offset < limit:
            require(len(seen) < 12 and offset + 8 <= limit, "MP4 top-level box table is truncated")
            source.seek(offset)
            length, label = unpack_from(">I4s", source.read(8))
            require(label in (b"ftyp", b"uuid", b"mdat", b"moov", b"free", b"wide"),
                    "MP4 has an unsupported top-level box")
            require(8 <= length <= limit - offset and label not in seen, "MP4 top-level extent or identity is invalid")
            seen[label] = (offset, length)
            offset += length
    require(offset == limit and set(seen) >= {b"ftyp", b"mdat", b"moov"} and seen[b"ftyp"][0] == 0,
            "MP4 must have one initial ftyp, a media body and one movie index")
    require(seen[b"ftyp"][1] <= 256 and seen[b"moov"][1] <= 8 * 1024**2,
            "MP4 type/metadata box exceeds the local input limit")
    return seen


def read_at(stream, offset, count):
    stream.seek(offset)
    out = stream.read(count)
    require(len(out) == count, "Native clip or metadata extent is truncated")
    return out


def probe(path, ffprobe, arguments):
    return json.loads(subprocess.run([str(ffprobe), "-v", "error", "-protocol_whitelist", "file,pipe",
                                      "-enable_drefs", "0", "-use_absolute_path", "0", *arguments,
                                      "-of", "json", str(path)],
                                     capture_output=True, check=True, timeout=75).stdout)


def layout(path, ffprobe):
    picked = probe(path, ffprobe, ["-show_streams", "-show_entries",
        "stream=codec_type,codec_name,width,height,pix_fmt,r_frame_rate,nb_frames,duration_ts,"
        "start_pts,time_base,channels,sample_rate,extradata_hash", "-show_data_hash", "sha256"])
    require([row["codec_type"] for row in picked["streams"]] == ["video", "audio"],
            "Ward replacement must have one picture track followed by one audio track")
    video, audio = ({key: info for key, info in row.items() if key not in ("disposition", "tags")}
                    for row in picked["streams"])
    require(video["codec_name"] == "h264" and audio["codec_name"] == "aac"
            and video.get("pix_fmt") == "yuv420p" and int(video["nb_frames"]) <= PACKET_LIMIT,
            "Ward replacement requires bounded native-style H.264 video and AAC")
    return video, audio


def packets(path, ffprobe, selector, *, audio=False):
    fields = "pts,dts,duration,size,data_hash,side_data_list" if audio else "pts,duration"
    data = probe(path, ffprobe, ["-select_streams", selector, "-read_intervals", f"%+#{PACKET_LIMIT}",
        "-show_packets", "-show_data_hash", "sha256", "-show_entries", f"packet={fields}"])
    result = data["packets"]
    require(0 < len(result) < PACKET_LIMIT, "MP4 packet count exceeds the admissible timeline")
    return result


def retain_original_uuid(original, candidate):
    old, new = boxes(original), boxes(candidate)
    require(old.get(b"uuid", (0, 0))[1] == 40, "Original Ward opaque UUID box is not the pinned shape")
    with original.open("rb") as source:
        opaque = read_at(source, *old[b"uuid"])
    if b"uuid" in new:
        require(new[b"uuid"][1] == len(opaque), "Replacement altered original opaque metadata")
        with candidate.open("rb") as source:
            require(read_at(source, *new[b"uuid"]) == opaque, "Replacement altered original opaque metadata")
    else:
        require(candidate.stat().st_size + len(opaque) <= CLIP_LIMIT, "Replacement and opaque metadata exceed the maximum")
        with candidate.open("ab") as stream:
            stream.write(opaque)
    boxes(candidate)


def qualify_media(old, incoming, ffprobe):
    retain_original_uuid(old, incoming)
    before, baseline_audio = layout(old, ffprobe)
    after, current_audio = layout(incoming, ffprobe)
    for item in (before, after):
        item.pop("extradata_hash", None)  # Video has changed and may have new H.264 parameter bytes.
    trim = int(after.pop("duration_ts")) - int(before.pop("duration_ts"))
    require(before == after and abs(trim) <= 5, "Replacement changes the original video shape or native time base")
    audio_header_delta = int(current_audio.pop("duration_ts")) - int(baseline_audio.pop("duration_ts"))
    # The muxer's audio track edit-list duration can include less than one
    # AAC packet of rounding. Packet PTS, duration, bytes and skip metadata
    # are compared independently and must all be identical.
    require(abs(audio_header_delta) <= 1024, "Replacement AAC track duration exceeds one packet of native tolerance")
    require(baseline_audio == current_audio and packets(old, ffprobe, "a:0", audio=True)
            == packets(incoming, ffprobe, "a:0", audio=True),
            "Replacement changes the original AAC stream or packet timing/bytes")
    old_picture, new_picture = (sorted((int(entry["pts"]), int(entry["duration"]))
                                       for entry in packets(path, ffprobe, "v:0")) for path in (old, incoming))
    require(len(old_picture) == len(new_picture) == int(before["nb_frames"])
            and [point for point, _ in old_picture] == [point for point, _ in new_picture],
            "Replacement changes picture count or presentation timestamps")
    require(old_picture[:-1] == new_picture[:-1]
            and abs(old_picture[-1][1] - new_picture[-1][1]) <= 5,
            "Replacement changes picture durations outside the final native tolerance")
    return dict(frames=len(old_picture), video_duration_delta_native_ticks=trim,
                audio_declared_duration_delta_samples=audio_header_delta,
                exact_audio=True, exact_picture_presentation_times=True, opaque_uuid_exact=True)


def cast_clips(index):
    result = {member.state.path_id: member for member in index.members if member.state.class_id == 329}
    require(set(result) == set(CLIP_OBJECTS), "Unity source does not have the exact original four Ward VideoClip IDs")
    return result


def snapshot_input(source, out, *, maximum):
    require(source.is_file() and 0 < source.stat().st_size <= maximum, "Input file exceeds its bounded size")
    data_hash, size = sha256(), 0
    with source.open("rb") as incoming, out.open("xb") as target:
        while chunk := incoming.read(2 * 1024**2):
            size += len(chunk)
            require(size <= maximum, "Input file grew beyond its byte budget")
            data_hash.update(chunk)
            target.write(chunk)
    require(size == source.stat().st_size and data_hash.hexdigest() == digest(source),
            "Input file changed while capturing its private snapshot")
    return data_hash.hexdigest()


def prepare_clips(assets, index, media, edits, files, ffprobe):
    native = cast_clips(index)
    ready, facts = {}, {}
    for number, user_file in sorted(edits.items()):
        member = native[number]
        descriptor = read_at(assets, index.state.data_offset + member.state.relative_offset, member.size)
        require(sha256(descriptor).hexdigest() == CLIP_OBJECTS[number],
                "VideoClip object identity changed in the exported native assets")
        offset, count, alpha = unpack_from("<QQB", descriptor, len(descriptor) - 17)
        require(0 < count <= CLIP_LIMIT and offset + count <= MEDIA_BYTES and alpha == 0,
                "Ward VideoClip does not have a bounded plain external MP4 span")
        before, candidate = files / f"{number}-old.mp4", files / f"{number}-edited.mp4"
        before.write_bytes(read_at(media, offset, count))
        captured = snapshot_input(user_file, candidate, maximum=CLIP_LIMIT)
        qa = qualify_media(before, candidate, ffprobe)
        after_sha = digest(candidate)
        require(after_sha != digest(before), "Supplied media has no native change")
        ready[number] = member, descriptor, candidate, after_sha
        facts[number] = dict(replacement_input_sha256=captured, native_mp4_sha256=after_sha,
                             native_mp4_bytes=candidate.stat().st_size, **qa)
    return ready, facts


def verified_pair(codec, out_pair, assets, index, prepared):
    patch_keys = {entry[0].key for entry in prepared.values()}
    with (out_pair / ASSET_NAME).open("rb") as after, (out_pair / MEDIA_NAME).open("rb") as rebuilt:
        previous = codec.inspect(after, CONFIG)
        require(len(index.members) == len(previous.members) and all(
                previous.member(old.key) == old for old in index.members if old.key not in patch_keys),
                "Ward rebuild changed an unrelated SerializedFile record")
        prefix = sha256()
        for raw in codec.blocks(rebuilt, 0, MEDIA_BYTES):
            prefix.update(raw)
        require(prefix.hexdigest() == MEDIA_SHA256, "Ward rebuild changed the original video sidecar prefix")
        cursor = 0
        for raw in codec.blocks(assets, index.state.data_offset, index.state.size - index.state.data_offset):
            require(raw == read_at(after, previous.state.data_offset + cursor, len(raw)),
                    "Ward rebuild changed original nonvideo native object bytes")
            cursor += len(raw)
        for number, (member, descriptor, path, data_sha) in prepared.items():
            result = previous.member(member.key)
            current = read_at(after, previous.state.data_offset + result.state.relative_offset, result.size)
            new_offset, new_length, alpha = unpack_from("<QQB", current, len(current) - 17)
            require(current[:-17] == descriptor[:-17] and alpha == 0 and new_offset >= MEDIA_BYTES
                    and new_offset % 16 == 0 and new_length == path.stat().st_size,
                    "Ward rebuilt descriptor lost identity or exact external placement")
            loaded = sha256()
            for raw in codec.blocks(rebuilt, new_offset, new_length):
                loaded.update(raw)
            require(loaded.hexdigest() == data_sha, f"Reopened native MP4 {number} differs from its staged bytes")


def publish_pair(assets, media, edits, destination, ffprobe, *, codec):
    """Read an ordinary Ward v2 native export, publish a separate complete video pair."""
    assets, media, destination, ffprobe = map(Path, (assets, media, destination, ffprobe))
    require(assets.name == ASSET_NAME and media.name == MEDIA_NAME and ffprobe.is_file(),
            "Provide named native Ward assets and the local ffprobe executable")
    require(assets.is_file() and media.is_file() and assets.stat().st_size <= ASSET_LIMIT
            and media.stat().st_size == MEDIA_BYTES,
            "Ward source physical asset pair exceeds its pinned bounds")
    require(destination.parent.is_dir() and not destination.exists() and not destination.is_symlink(),
            "Choose a fresh output folder within an existing directory")
    require(edits and set(edits) <= set(CLIP_OBJECTS), "Select one or more exact Ward VideoClip IDs")
    require(digest(media) == MEDIA_SHA256, "Ward original resources.resource is not the pinned source")
    saved = digest(assets)
    with TemporaryDirectory(prefix=".ward-video-", dir=destination.parent) as temp, assets.open("rb") as source_assets, media.open("rb") as source_media:
        work = Path(temp)
        out_pair = work / "pair"
        out_pair.mkdir()
        index = codec.inspect(source_assets, CONFIG)
        preparation, facts = prepare_clips(source_assets, index, source_media, edits, work, ffprobe)
        replacements = {}
        with (out_pair / MEDIA_NAME).open("xb") as output:
            source_media.seek(0)
            copyfileobj(source_media, output, 2 * 1024**2)
            for number, (member, descriptor, path, _hash) in preparation.items():
                output.write(bytes(-output.tell() % 16))
                offset, count = output.tell(), path.stat().st_size
                require(offset + count <= MEDIA_LIMIT, "Output sidecar exceeds its expected local limit")
                with path.open("rb") as source:
                    copyfileobj(source, output, 2 * 1024**2)
                replacements[member.key] = BytesIO(descriptor[:-17] + pack("<QQB", offset, count, 0))
                facts[number]["new_offset"] = offset
        with (out_pair / ASSET_NAME).open("xb") as output:
            codec.rebuild(source_assets, index, replacements, output, CONFIG)
        verified_pair(codec, out_pair, source_assets, index, preparation)
        require(digest(assets) == saved and digest(media) == MEDIA_SHA256,
                "Ward inputs changed during the local pair transaction")
        require(not destination.exists() and not destination.is_symlink(), "Ward output folder already appeared")
        out_pair.rename(destination)
    return facts
