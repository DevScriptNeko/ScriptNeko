# SPDX-License-Identifier: GPL-3.0-only
"""Prepare a release-owned replacement pair from authorized Ward MP4 uploads."""
from contextlib import ExitStack, contextmanager
from os import environ
from pathlib import Path
from shutil import disk_usage
from subprocess import SubprocessError
from tempfile import TemporaryDirectory

from scriptneko.adapters.game_patch_cinderella_compact import checked_copy
from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_assets.plugins import _scope
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.reader import hash_stream
from .game_patch_ward_media_pair import (
    ASSET_LIMIT, ASSET_NAME, CLIP_LIMIT, CLIP_OBJECTS, MEDIA_BYTES, MEDIA_NAME,
    MEDIA_SHA256, WardVideoError, publish_pair,
)

FAMILY = "profile_the_25th_ward"
PROFILE = (FAMILY + ":windows-steam-scene-texture-v2-media", "2.1.0")
ASSETS = "The25thWard_Data/" + ASSET_NAME
MEDIA = "The25thWard_Data/" + MEDIA_NAME
RES = ASSETS + ".resS"
PREFIX = "scriptneko-ward-mp4"
TOOL_ENV = "SCRIPTNEKO_WARD_TRUSTED_FFPROBE"
TOOL_PIN = "54b944d6095c4588d7548424d7acd5118390a9d4f01b1c92f841547fc9a7429c"
STOCK = {
    ASSETS: (80_085_868, "3efff9e579d96d1cfe53b0ae99bf3f49dcf220ed7b903de8cd91cd7cca73424c"),
    MEDIA: (MEDIA_BYTES, MEDIA_SHA256),
    RES: (1_028_812_480, "99d6addf2df3cd51836bafb38829deed7a66f1a46e9986277a119585b860880c"),
}
CLIPS = {f"{number}.mp4": number for number in CLIP_OBJECTS}


def require(condition, message, code="invalid"):
    if not condition:
        raise GameAssetError(code, message)


def selections(plan, rows):
    candidates = {}
    for row in rows:
        folder, _, member = row['path'].partition("/")
        if folder.casefold() != PREFIX:
            continue
        require(folder == PREFIX and member in CLIPS and member not in candidates,
                "Select a unique prepared Ward VideoClip ID")
        require(64 <= row['size'] <= CLIP_LIMIT, "Prepared Ward clip exceeds its supported size", "limit")
        candidates[member] = row
    if candidates:
        pins = {row['name']: (row['size'], row['sha256']) for row in plan['files'] if row['name'] == row['path']}
        require(all(pins.get(name) == fingerprint for name, fingerprint in STOCK.items()),
                "Capture the exact Ward 2.1 asset and sidecar originals before adding a movie", "lineage")
    return candidates


@contextmanager
def trusted_ffprobe(check):
    path = Path(environ.get(TOOL_ENV, ""))
    require(path.is_absolute() and path.name.casefold() == "ffprobe.exe",
            "Configure the qualified local Ward ffprobe", "decoder_unavailable")
    with ExitStack() as lease:
        try:
            stream = lease.enter_context(open_readonly(path.parent, path.name, prevent_changes=True))
            observed = hash_stream(stream, 128 * 1024**2, check)
        except (OSError, ValueError) as error:
            if isinstance(error, GameAssetError) and error.code in {"cancelled", "shutdown"}:
                raise
            raise GameAssetError("decoder_unavailable", "Cannot open the qualified local Ward ffprobe") from error
        require(observed["sha256"] == TOOL_PIN, "The configured Ward ffprobe checksum differs", "decoder_unavailable")
        yield path


@contextmanager
def prepare(runtime, profile, plan, outputs, originals, extras, scratch, check):
    choices = selections(plan, extras)
    if not choices:
        yield outputs, extras
        return
    require((profile['profile_id'], profile['version']) in (PROFILE, ('profile_the_25th_ward:windows-steam-scene-texture-v2-title-logo', '2.2.0'), ('profile_the_25th_ward:windows-steam-scene-texture-v2-placebo', '2.3.0'), ('profile_the_25th_ward:windows-steam-scene-texture-v2-managed-display', '2.4.0')),
            "Select the qualified Ward 2.1 prepared movie recipe", "lineage")
    paths = {row['name']: row for row in outputs}
    require(len(paths) == len(outputs) and set(STOCK) <= paths.keys(),
            "Ward video merge requires an ordinary native workspace export", "conflict")
    require((paths[MEDIA]['size'], paths[MEDIA]['sha256']) == STOCK[MEDIA],
            "Prepared Ward movie conflicts with an edited native sidecar", "conflict")
    import_bytes = sum(row['size'] for row in choices.values())
    require(disk_usage(scratch).free > 2*MEDIA_BYTES + 3*import_bytes + 2*ASSET_LIMIT,
            "Insufficient space to verify the prepared Ward media pair", "disk_space")
    with TemporaryDirectory(dir=scratch, prefix="sn-ward-patch-") as directory, ExitStack() as lease:
        root = Path(directory)
        ffprobe = lease.enter_context(trusted_ffprobe(check))
        native_sidecar = Path(originals[MEDIA])
        captured_sidecar = root / MEDIA_NAME
        checked_copy(native_sidecar,captured_sidecar,{'size':MEDIA_BYTES,'sha256':MEDIA_SHA256},
                     MEDIA_BYTES,check,code="source_changed")
        delivered = paths[ASSETS]
        edited_assets = root / ASSET_NAME
        checked_copy(delivered['path'], edited_assets, {key: delivered[key] for key in ('size','sha256')},
                     ASSET_LIMIT, check)
        copies = {}
        for member, upload in choices.items():
            path = root / member
            checked_copy(upload['source'], path, {key: upload[key] for key in ('size','sha256')},
                         CLIP_LIMIT, check, code="upload_changed")
            copies[CLIPS[member]] = path
        pair = root / "pair"
        try:
            with runtime.plugins.operation("vn_unity_container", invocation=_scope()) as provider:
                codec = provider.archive_codecs["vn_unity_container:serialized"]
                result = publish_pair(edited_assets, captured_sidecar, copies, pair, ffprobe, codec=codec)
        except (WardVideoError, SubprocessError, KeyError, ValueError, OSError) as error:
            raise GameAssetError("invalid", "Prepared Ward media does not match the native MP4 contract") from error
        require(set(result) == set(copies), "Ward output pair did not reopen all requested clips", "output_changed")
        for name, path in ((ASSETS, pair / ASSET_NAME), (MEDIA, pair / MEDIA_NAME)):
            with path.open("rb") as stream:
                pins = hash_stream(stream, 2*1024**3, check)
            paths[name] = {**paths[name], **pins, "path": path}
        hidden = {row['path'] for row in choices.values()}
        yield [paths[row['name']] for row in outputs], [row for row in extras if row['path'] not in hidden]
