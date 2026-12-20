# SPDX-License-Identifier: GPL-3.0-only
"""Read optional speaker contexts from qualified, captured native project sources."""
from collections import OrderedDict, defaultdict
from hashlib import sha256
from threading import RLock
from xml.etree import ElementTree

from scriptneko.game_assets.workspace import load_workspace
from scriptneko.paths import within
from .native_game_binding import validate_import_binding
from .native_stable_author_display import StableAuthorDisplay
from .native_ink_actor_display import InkActorDisplay
from .native_gsc_append_context import GscAppendContext
from .native_eliza_chat_display import ElizaChatDisplay


DATA = "package.nw/data.js"
RUNTIME = "package.nw/c2runtime.js"
VERSION = "1.6.0"
PROFILE_PREFIX = "profile_tokyo_dark_combined:"
LANGUAGES = {
    'profile_tokyo_dark_static:en-windows-cumulative-stock-static': ("package.nw/english.xml", "f37e0b621070b2502cad57d911478e3a7bd062dda6a7cdd7d7bda18ce718f526"),
    'profile_tokyo_dark_combined:en-windows-three-vp8-and-shared-save-slot-labels': ("package.nw/english.xml", "f37e0b621070b2502cad57d911478e3a7bd062dda6a7cdd7d7bda18ce718f526"),
    'profile_tokyo_dark_combined:en-windows-short-sign-png': ("package.nw/english.xml", "f37e0b621070b2502cad57d911478e3a7bd062dda6a7cdd7d7bda18ce718f526"),
    'profile_tokyo_dark_combined:en-windows-audited-short-png-previews': ("package.nw/english.xml", "f37e0b621070b2502cad57d911478e3a7bd062dda6a7cdd7d7bda18ce718f526"),
    PROFILE_PREFIX + "en-windows-tv-choice-v7": (
        "package.nw/english.xml", "f37e0b621070b2502cad57d911478e3a7bd062dda6a7cdd7d7bda18ce718f526",
    ),
    PROFILE_PREFIX + "ja-windows-tv-choice-v7": (
        "package.nw/japanese.xml", "4eee256d58bae042334786728b76d17d06aa5e1ad16dd629d038a3a7537b53fe",
    ),
}
DOCUMENT_PREFIX = "documents/" + sha256(DATA.encode("utf-8")).hexdigest()[:16] + "/"
DOCUMENT_KEYS = frozenset(DOCUMENT_PREFIX + xml for xml, _ in LANGUAGES.values())
SOURCED_UNIT_PREFIX = "/textscript[1]/levels[1]/"
MAX_SOURCE = {DATA: 16 * 1024**2, RUNTIME: 2 * 1024**2}


def _pinned_bytes(root, source, maximum, expected):
    if source["sha256"] != expected:
        raise ValueError("Captured native source has the wrong pin")
    with within(root, source["original_path"]).open("rb") as stream:
        raw = stream.read(maximum + 1)
    if len(raw) > maximum or sha256(raw).hexdigest() != expected:
        raise ValueError("Captured native source has changed")
    return raw


def _native_text(tree, path):
    for piece in path.removeprefix("/textscript/").split("/"):
        matches = tree.findall(piece)
        if len(matches) != 1:
            raise ValueError("Expected one element along the approved native XML path")
        tree, = matches
    return tree.text


class NativeSpeakerContexts:
    def __init__(self, runtime):
        self.runtime = runtime
        self.feed_display = StableAuthorDisplay(runtime)
        self.ink_display = InkActorDisplay(runtime)
        self.gsc_append = GscAppendContext(runtime)
        self.eliza_chat_display = ElizaChatDisplay(runtime)
        self.cache = OrderedDict()
        self.lock = RLock()

    def __call__(self, connection, project, rows):
        identity = project.metadata.get("_game_assets_import")
        if not identity:
            return
        documents = defaultdict(list)
        self.feed_display(connection, project, rows)
        self.ink_display(project, rows)
        self.gsc_append(project, rows)
        self.eliza_chat_display(project, rows)
        for row in rows:
            if (row["file_key"] in DOCUMENT_KEYS and not row["speaker"]
                    and isinstance(row["unit_id"], str) and row["unit_id"].startswith(SOURCED_UNIT_PREFIX)
                    and isinstance(row["source_text"], str)):
                documents[row["document_id"]].append(row)
        for document_id, page in documents.items():
            try:
                lookup = self._lookup(connection, project, document_id, identity)
            except (OSError, ValueError, KeyError, TypeError, ElementTree.ParseError):
                # Ordinary editing keeps working when the optional source context is unavailable.
                continue
            for row in page:
                fact = lookup.get(row["unit_id"])
                if fact is not None and sha256(row["source_text"].encode("utf8")).hexdigest() == fact[0]:
                    row["speaker_contexts"] = [dict(context) for context in fact[1]]

    def _lookup(self, connection, project, document_id, identity):
        baseline = connection.execute(
            """SELECT d.file_key,b.source_hash FROM documents d JOIN document_baselines b ON b.document_id=d.id
               WHERE d.project_id=? AND d.id=?""", (project.id, document_id)
        ).fetchone()
        if baseline is None:
            return {}
        key = (project.id, document_id, identity, baseline["source_hash"])
        with self.lock:
            if key in self.cache:
                self.cache.move_to_end(key)
                return self.cache[key]
            result = self._fresh(project, baseline, identity)
            if result:
                self.cache[key] = result
                if len(self.cache) > 8:
                    self.cache.popitem(last=False)
            return result

    def _fresh(self, project, baseline, identity):
        from .tokyo_dark_speaker_routes import DATA_SHA256, RUNTIME_SHA256, SHARED_FIELDS

        imports = self.runtime.game_asset_projects
        job = imports._load(identity)
        profile = job.get("profile", {})
        version_by_id = dict((('profile_tokyo_dark_combined:en-windows-three-vp8-and-shared-save-slot-labels', '1.9.0'), ('profile_tokyo_dark_combined:en-windows-short-sign-png', '1.10.0'), ('profile_tokyo_dark_combined:en-windows-audited-short-png-previews', '1.11.0')))
        version_by_id['profile_tokyo_dark_static:en-windows-cumulative-stock-static'] = '1.14.0'
        required_version = version_by_id.get(profile.get("profile_id"), VERSION)
        if job["state"] != "ready" or profile.get("version") != required_version:
            return {}
        binding = LANGUAGES.get(job["profile"]["profile_id"])
        if binding is None:
            return {}
        locale_xml, xml_pin = binding
        if baseline["file_key"] != DOCUMENT_PREFIX + locale_xml:
            return {}
        workspace = load_workspace(within(imports._directory(identity), "workspace"))
        validate_import_binding(job, workspace, project)
        source = next((asset for asset in workspace.manifest["assets"]
                       if asset["kind"] == "dialogue" and asset["member_name"] == locale_xml
                       and asset["document_path"] == baseline["file_key"]), None)
        if source is None or source["native_sha256"] != baseline["source_hash"]:
            return {}
        originals = {item["name"]: item for item in workspace.manifest["sources"]}
        _pinned_bytes(workspace.root, originals[DATA], MAX_SOURCE[DATA], DATA_SHA256)
        _pinned_bytes(workspace.root, originals[RUNTIME], MAX_SOURCE[RUNTIME], RUNTIME_SHA256)
        xml = originals[locale_xml]
        tree = ElementTree.fromstring(_pinned_bytes(workspace.root, xml, 8 * 1024**2, xml_pin))
        projected = {}
        for path, calls in SHARED_FIELDS.items():
            body = _native_text(tree, path)
            records = []
            for name_path, sheet, consumer, action in calls:
                name = _native_text(tree, name_path)
                if not name or not name.strip() or len(name) > 200:
                    raise ValueError("Native speaker label differs from the approved map")
                records.append({"speaker": name, "event_sheet": sheet, "action": action, "consumer": consumer})
            if not body or len({row["speaker"] for row in records}) != 2:
                raise ValueError("Shared native XML body differs from the approved map")
            indexed = "/" + "/".join(piece + "[1]" for piece in path.lstrip("/").split("/"))
            projected[indexed] = (sha256(body.encode("utf8")).hexdigest(), records)
        return projected
