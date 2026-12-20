# SPDX-License-Identifier: GPL-3.0-only
"""Read only pinned video sources of a published import.

Installed catalog references additionally require a direct local session.
Never expose absolute paths or bytes outside a verified video.
"""

from collections import OrderedDict
from contextlib import ExitStack
from hashlib import sha256
import os
from pathlib import PurePosixPath
from threading import Lock

from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_assets.workspace import load_workspace
from scriptneko.game_library.paths import GameLibraryPathError, file_identity, open_readonly
from scriptneko.paths import within
from scriptneko.services.edits import EditError
from .game_library_content import TYPES, signature, standalone_pins, trusted_videos
from .native_game_binding import validate_import_binding
from .movie_preview import DEMUX, MEMBER_DEMUX, PreviewCache, encoder
from .movie_members import movie_member, storage_available

UNAVAILABLE = (
    ImportError,
    OSError,
    ValueError,
    TypeError,
    KeyError,
    GameAssetError,
    GameLibraryPathError,
)


def _video(stream, src):
    if "offset" in src:
        return movie_member(stream, src)
    return stream


def _matches(stream, src, ext):
    if "library_identity" in src and dict(file_identity(stream)) != src["library_identity"]:
        return False
    if "offset" not in src and os.fstat(stream.fileno()).st_size != src["size"]:
        return False
    # Archive members were fully verified at import. Check the original
    # identity here and verify decoded bytes on open, not on every listing.
    return "storage" in src or signature(_video(stream, src), ext)


class VideoMedia:
    def __init__(self, imports):
        self.imports = imports
        self.verified = OrderedDict()
        self.lock = Lock()
        self.previews = PreviewCache()

    def candidates(self, project, *, local=False):
        identity = project.metadata.get("_game_assets_import")
        if not identity:
            return
        job = self.imports._load(identity)
        if (job["state"] != "ready" or type(job.get("intent")) is not dict
                or job["intent"].get("videos", True) is not True):
            return
        workspace = load_workspace(
            within(self.imports._directory(identity), "workspace")
        )
        validate_import_binding(job, workspace, project)
        pins = standalone_pins(workspace.manifest["profile"])
        seen = set()
        for src in workspace.manifest["sources"]:
            name = src["name"]
            ext = PurePosixPath(name).suffix.lower()
            if (
                ext in TYPES
                and src["size"] > 0
                and pins.get(name) == src["sha256"]
            ):
                key = sha256(
                    (project.id + "\0" + name + "\0" + src["sha256"]).encode()
                ).hexdigest()
                seen.add(name.casefold())
                yield key, workspace.root, src, ext
        if not local or job.get("source_transport") != "library" or job["intent"].get("videos") is not True:
            return
        from .game_library import GameLibrary
        source = GameLibrary.validate_source(job)
        if not source.get("video_files"):
            return
        has_encoder = bool(encoder())
        bink_ready = None
        for item in trusted_videos(source):
            name = item.get("member", item["relative_path"])
            demux = MEMBER_DEMUX if "offset" in item else DEMUX
            if 'storage' in item and not storage_available(item['storage']):
                continue
            if name.casefold() in seen:
                continue
            if name.lower().endswith(".bk2"):
                if bink_ready is None:
                    from .bink_movie_preview import available as bink_available
                    bink_ready = bink_available()
                if not bink_ready:
                    continue
            elif PurePosixPath(name).suffix.lower() in demux and not has_encoder:
                continue
            src = dict(name=name, original_path=item["relative_path"], library_identity=item["identity"],
                       size=item["size"], sha256=item["sha256"])
            if "offset" in item:
                src["offset"] = item["offset"]
                if "storage" in item:
                    src["storage"] = item["storage"]
                    src["container_hash"] = item["container_hash"]
            key = sha256((project.id + "\0" + name + "\0" + src["sha256"]).encode()).hexdigest()
            yield key, source["root"], src, PurePosixPath(name).suffix.lower()

    def inventory(self, project, *, local=False):
        result = []
        try:
            for key, root, src, ext in self.candidates(project, local=local):
                try:
                    with open_readonly(
                        root,
                        src["original_path"],
                        prevent_changes=True,
                        writable_parents="library_identity" not in src,
                    ) as f:
                        if _matches(f, src, ext):
                            result.append(
                                dict(
                                    id=key,
                                    name=src["name"],
                                    size=src["size"],
                                    fingerprint=src["sha256"],
                                )
                            )
                except UNAVAILABLE:
                    continue
        except UNAVAILABLE:
            # Missing native jobs must not prevent editing local subtitle tracks.
            return []
        return result

    def verify(self, key, f, src):
        stat = os.fstat(f.fileno())
        if stat.st_size != src.get("library_identity", src)["size"]:
            return False
        # Avoid hashing a large immutably opened file again on every seek.
        token = (
            key, src["original_path"], src.get("offset"), src.get("container_hash"),
            stat.st_dev,
            stat.st_ino,
            stat.st_size,
            stat.st_mtime_ns,
            stat.st_ctime_ns,
        )
        with self.lock:
            if token in self.verified:
                return True
        if "storage" in src:
            archive = sha256()
            f.seek(0)
            for block in iter(lambda: f.read(1024**2), b""):
                archive.update(block)
            if archive.hexdigest() != src["container_hash"]:
                return False
        f = _video(f, src)
        digest = sha256()
        for block in iter(lambda: f.read(1024**2), b""):
            digest.update(block)
        f.seek(0)
        if digest.hexdigest() != src["sha256"]:
            return False
        with self.lock:
            self.verified[token] = True
            if len(self.verified) > 128:
                self.verified.popitem(last=False)
        return True

    def open(self, project, identity, stack: ExitStack, *, local=False):
        try:
            for key, root, src, ext in self.candidates(project, local=local):
                if key == identity:
                    f = stack.enter_context(
                        open_readonly(
                            root,
                            src["original_path"],
                            prevent_changes=True,
                            writable_parents="library_identity" not in src,
                        )
                    )
                    if _matches(f, src, ext) and self.verify(key, f, src):
                        f = _video(f, src)
                        demux = MEMBER_DEMUX if "offset" in src else DEMUX
                        if local and "library_identity" in src and ext in demux:
                            if ext == '.ivf' and 'offset' in src:
                                from .dr1_ivf import bind
                                f = bind(root, src, f)
                            return stack.enter_context(self.previews.open(key, f, ext))
                        return f, src["size"], TYPES[ext]
                    break
        except UNAVAILABLE:
            pass
        raise EditError("not_found", "Project video unavailable")
