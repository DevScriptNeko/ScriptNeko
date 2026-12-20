# SPDX-License-Identifier: GPL-3.0-only
"""Manual subtitles. No media bytes or filesystem paths are accepted."""

import re

from .edits import EditError

MAX_JSON = 4 * 1024**2
MAX_SAFE = 2**53 - 1
STYLE = {"fontSize", "color", "outlineColor", "outline", "alignment", "bold"}


def require(ok, field):
    if not ok:
        raise EditError("invalid", f"Invalid subtitle {field}")


def number(n, minimum, maximum):
    return type(n) is int and minimum <= n <= maximum


def valid_name(value):
    return (
        type(value) is str
        and 0 < len(value) <= 512
        and not re.search(r"[\\:\x00-\x1f\x7f-\x9f\ud800-\udfff]", value)
        and all(part.strip() not in ("", ".", "..") for part in value.split("/"))
    )


def validate_motion(motion):
    require(
        type(motion) is dict and set(motion) == {"layer", "easing", "keys"},
        "motion fields",
    )
    require(
        number(motion["layer"], 0, 99) and motion["easing"] in ("linear", "smooth"),
        "motion settings",
    )
    keys = motion["keys"]
    require(type(keys) is list and 1 <= len(keys) <= 64, "keyframe count")
    # Times and coordinates are in ten-thousandths of cue duration and frame size.
    previous = -1
    for key in keys:
        require(
            type(key) is dict
            and set(key) == {"t", "x", "y", "scale", "rotation", "opacity"}
            and number(key["t"], previous + 1, 10000)
            and number(key["x"], 0, 10000)
            and number(key["y"], 0, 10000)
            and number(key["scale"], 10, 500)
            and number(key["rotation"], -360, 360)
            and number(key["opacity"], 0, 100),
            "keyframe",
        )
        previous = key["t"]


def validate(data):
    require(
        type(data) is dict
        and set(data)
        == {
            "name",
            "size",
            "fingerprint",
            "duration_ms",
            "expected_revision",
            "cues",
            "style",
        },
        "fields",
    )
    require(valid_name(data["name"]), "file name")
    require(number(data["size"], 1, MAX_SAFE), "file size")
    require(number(data["expected_revision"], 0, MAX_SAFE), "revision")
    require(number(data["duration_ms"], 1, 359999999), "duration")
    require(
        type(data["fingerprint"]) is str
        and re.fullmatch("[0-9a-f]{64}", data["fingerprint"]),
        "SHA256",
    )
    style = data["style"]
    require(type(style) is dict and set(style) == STYLE, "style fields")
    require(
        number(style["fontSize"], 16, 96)
        and number(style["outline"], 0, 6)
        and type(style["bold"]) is bool
        and type(style["alignment"]) is int
        and style["alignment"] in (2, 5, 8),
        "style",
    )
    for field in ("color", "outlineColor"):
        require(
            type(style[field]) is str and re.fullmatch("#[0-9a-fA-F]{6}", style[field]),
            field,
        )
    require(type(data["cues"]) is list and len(data["cues"]) <= 10000, "cue count")
    previous = 0
    for cue in data["cues"]:
        require(
            type(cue) is dict
            and set(cue) - {"source_text", "motion"} == {"start_ms", "end_ms", "text"},
            "cue fields",
        )
        if "motion" in cue:
            validate_motion(cue["motion"])
        require(
            number(cue["start_ms"], previous, data["duration_ms"] - 1)
            and number(cue["end_ms"], cue["start_ms"] + 1, data["duration_ms"]),
            "cue timing",
        )
        previous = cue["start_ms"]
        for value in (cue["text"], cue.get("source_text", "")):
            require(
                type(value) is str
                and len(value) <= 4096
                and not re.search(
                    r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\ud800-\udfff]", value
                ),
                "cue text",
            )
        require(cue["text"].strip() or cue.get("source_text", "").strip(), "empty cue")


def access(work, actor, pid, write=False, *, native_media=False):
    if type(actor.user_id) is not int:
        raise EditError("sign_in_required", "Sign in required")
    rights = work.edits.authorize(actor, pid, "native", module="movies")
    can_edit = rights["max_status"] > 0
    if write and not can_edit:
        raise EditError("forbidden", "Project editing role required")
    if native_media and not rights["admin"]:
        raise EditError("forbidden", "Native game sources require an administrator")
    return can_edit, rights["admin"]


class VideoSubtitles:
    def __init__(self, work, media):
        self.work, self.media = work, media

    def authorize(self, actor, pid, write=False):
        with self.work() as work:
            return access(work, actor, pid, write)[0]

    def index(self, actor, pid, *, local=False):
        with self.work() as work:
            editable, admin = access(work, actor, pid)
            project = work.project(pid) if admin else None
            tracks = work.summaries(pid)
        videos = self.media.inventory(project, local=local) if project else []
        return dict(success=True, can_edit=editable, tracks=tracks, videos=videos)

    def open_media(self, actor, pid, identity, stack, *, local=False):
        with self.work() as work:
            access(work, actor, pid, native_media=True)
            project = work.project(pid)
        result = self.media.open(project, identity, stack, local=local)
        with self.work() as work:
            access(work, actor, pid, native_media=True)
        return result

    def detail(self, actor, pid, identity):
        with self.work() as work:
            editable, _ = access(work, actor, pid)
            return dict(success=True, can_edit=editable, track=work.get(pid, identity))

    def save(self, actor, pid, data):
        validate(data)
        with self.work(write=True) as work:
            access(work, actor, pid, True)
            track = work.save(pid, data)
            work.commit()
            return dict(success=True, can_edit=True, track=track)

    def delete(self, actor, pid, identity, data):
        require(
            type(data) is dict
            and set(data) == {"expected_revision"}
            and number(data["expected_revision"], 1, MAX_SAFE),
            "revision",
        )
        with self.work(write=True) as work:
            access(work, actor, pid, True)
            work.remove(pid, identity, data["expected_revision"])
            work.commit()
            return dict(success=True)
