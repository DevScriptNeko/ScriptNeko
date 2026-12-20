# SPDX-License-Identifier: GPL-3.0-only
"""Match an optional prepared movie to a captured, unchanged native file."""
from functools import partial

from plugins.vn_luca.lunaria_movie_bank import EXTRA_PROFILES as LUNARIA_REFERENCED_PROFILES

from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_assets.plugins import _scope
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.reader import hash_stream
from .game_patch_lunaria_mvt_auxiliary import compare_auxiliary
from .game_patch_lunaria_openings import admit as admit_lunaria_openings
from .game_patch_wee3_media import admit_wee3_media
from .game_patch_baldr_media import admit_openings as admit_baldr_media
from .game_patch_bustafellows_media import admit_bustafellows_movie
from .game_patch_clockwork_mpeg2 import admit_clockwork_movie
from .game_patch_umineko_answers_mpeg import admit_movies as admit_umineko_movies


MOVIE = "files/image/BGMOVIE.PAK"
MOVIE_SHA = "b37b7eab925237ff3f288022e48c67c68abcbf63b08ce230153920ce56cc8b3d"
LUNARIA_SHA = "65eae862f88cae444267a597bcc8dd89b3414eda05962a3e732a9a4e325a155d"
MAX_MOVIE_BYTES = 256 * 1024**2


def captured_luca_movie(plan):
    return next((row for row in plan["files"] if row["name"] == row["path"] == MOVIE
                 and (row["sha256"] == MOVIE_SHA or
                      (row["sha256"] == LUNARIA_SHA and row["size"] == 138_217_472))), None)


def admit_prepared_movies(runtime, plan, outputs, originals, extras, checkpoint, *, profile=None):
    extras = admit_lunaria_openings(profile, plan, outputs, originals, extras, checkpoint)
    extras = admit_wee3_media(runtime, plan, outputs, originals, extras, checkpoint)
    extras = admit_baldr_media(plan, outputs, originals, extras, checkpoint, profile=profile)
    extras = admit_bustafellows_movie(runtime, plan, outputs, originals, extras, checkpoint, profile=profile)
    extras = admit_clockwork_movie(plan, outputs, originals, extras, checkpoint, profile=profile)
    extras = admit_umineko_movies(plan, outputs, originals, extras, checkpoint, profile=profile)
    stock = captured_luca_movie(plan)
    candidate = next((row for row in extras if stock and row["path"] == stock["path"]), None)
    if candidate is None:
        return extras
    native = next(row for row in outputs if row["name"] == stock["name"])
    if native["sha256"] != stock["sha256"] or native["size"] != stock["size"]:
        raise GameAssetError("conflict", "The prepared movie would overwrite a native export change")
    if not 0 < candidate["size"] <= MAX_MOVIE_BYTES:
        raise GameAssetError("limit", "The prepared native movie archive exceeds its supported size")
    source, upload = originals[stock["name"]], candidate["source"]
    with open_readonly(source.parent, source.name, prevent_changes=True, writable_parents=True) as original:
        with open_readonly(upload.parent, upload.name, prevent_changes=True, writable_parents=True) as prepared:
            if hash_stream(prepared, MAX_MOVIE_BYTES, checkpoint=checkpoint) != {
                    "size": candidate["size"], "sha256": candidate["sha256"]}:
                raise GameAssetError("upload_changed", "The prepared movie archive changed after upload")
            prepared.seek(0)
            with runtime.plugins.operation("vn_luca", invocation=_scope()) as context:
                codec = context.archive_codecs["vn_luca:loopers-pak"]
                try:
                    profile_key = (profile.get("profile_id"), profile.get("version")) if profile else None
                    if stock["sha256"] == LUNARIA_SHA and profile_key in LUNARIA_REFERENCED_PROFILES:
                        edited = codec.verify_referenced_lunaria_movie_archive(
                            original, prepared, checkpoint, profile_key,
                            partial(compare_auxiliary, parent=source.parent))
                    else:
                        verify = (codec.verify_lunaria_prepared_movie_archive if stock["sha256"] == LUNARIA_SHA
                                  else codec.verify_prepared_movie_archive)
                        edited = verify(original, prepared, checkpoint)
                    if stock["sha256"] == LUNARIA_SHA and not edited:
                        raise GameAssetError("invalid", "Prepared movie archive contains no qualified movie changes")
                except ValueError as error:
                    if getattr(error, "code", None) in {"cancelled", "shutdown", "source_changed"}:
                        raise
                    raise GameAssetError("invalid", "Prepared movie archive failed native structural verification") from error
    native.update(path=upload, sha256=candidate["sha256"], size=candidate["size"])
    return [row for row in extras if row is not candidate]
