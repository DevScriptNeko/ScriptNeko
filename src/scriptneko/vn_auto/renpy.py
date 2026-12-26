"""Static Ren'Py hints for the existing inert archive and literal codecs.

An engine version selects exactly one container writer and RPC2 dialect.
Proving the archive, unlock marker, literal ownership and editability belongs
to the native codecs. Only loose RPY is offered as source text. Archived RPY
is ignored by the loader, and loose compiled siblings are caches.
"""

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from hashlib import sha256
import io
import re
import tokenize
from unicodedata import normalize

from scriptneko.game_assets.contracts import GameAssetError, member_name
from scriptneko.game_library.paths import file_identity, open_readonly
from .model import Binding, Container

ENGINE = "Ren'Py"
PLUGIN_IDS = ("vn_renpy_container",)
_INIT = "renpy/__init__.py"
_VERSION = "renpy/vc_version.py"
_SCRIPT = "game/script.rpy"
# Ren'Py 6.99.14.3.3347, MIT, https://github.com/renpy/renpy/tree/7bbe41d5a881e630357ee6dcfe0bd6605e2fbcb4/renpy
# loader.listdirfiles marks archived entries with no directory. In this build
# script.scan_script_files ignores such .rpy sources but retains compiled files.
_ARCHIVED_SOURCE_SKIP = {
    "renpy/script.py": "6964cd2505aedd363fab82d05b9e5a951d4a88ad45d098482f702447824796a7",
    "renpy/loader.py": "1d5c2a8fa3a4f8fd43b386afbd76cd8357791e413c21edc1f645daa239b13502",
}
METADATA = (_INIT, _VERSION, _SCRIPT, *_ARCHIVED_SOURCE_SKIP)


def skips_archived_sources(metadata, version):
    return version == "6.99.14.3.3347" and all(
        name in metadata and sha256(metadata[name]).hexdigest() == digest
        for name, digest in _ARCHIVED_SOURCE_SKIP.items()
    )

# The native JPEG writer only accepts changes representable exactly. An
# arbitrary pixel edit in a lossy stream cannot be guaranteed to round-trip.
_RASTERS = (".png", ".webp")
_HEADER = re.compile(rb"RPA-3\.0 ([0-9a-fA-F]{16}) [0-9a-fA-F]{8}\n")
_TUPLE = re.compile(r"version_tuple *= *\(((?:[0-9]{1,3}, *){3,4})vc_version\)")
_BUILD = re.compile(r"vc_version *= *([0-9]{1,10})")
_RELEASE = re.compile(r"""version *= *(['"])(8(?:\.[0-9]{1,10}){3})\1""")

# Only the explicitly qualified RPC2 projections in vn_renpy_container.
# Neither the RPC2 signature nor the wire protocol proves an engine version.
_DIALECTS = {
    "6.99.12.4.2187": "unlocked-literals-v1",
    "6.99.14.3.3347": "unlocked-literals-v1",
    "7.1.0.882": "unlocked-literals-v1",
    "7.1.1.929": "unlocked-literals-v1",
    "7.1.3.1092": "unlocked-literals-v1",
    "7.3.2.320": "unlocked-literals-v1",
    "7.3.4.596": "unlocked-literals-menu-selfref-v2",
    "7.3.5.606": "unlocked-literals-menu-start-say-percent-s-v5",
    "7.4.1.1270": "unlocked-literals-menu-start-say-v2",
    "7.4.4.1439": "unlocked-literals-menu-selfref-v2",
    "7.4.5.1648": "unlocked-literals-menu-selfref-v2",
    "7.4.11.2266": "unlocked-literals-menu-selfref-v2",
    "7.5.3.22090809": "py2-unlocked-literals-menu-start-say-v3",
    "8.0.3.22090809": "py3-unlocked-literals-menu-selfref-v2",
    "8.1.3.23091805": "py3-unlocked-literals-menu-selfref-v2",
    "8.3.0.24082114": "py3-unlocked-translatesay-v3",
    "8.3.4.24120703": "translatesay-start-v1",
}
_LEGACY = frozenset(("6.13.11.1715", "6.16.5.525"))
_LANGUAGE_PACK = re.compile(r"lang-([a-z]{2,3}(?:[-_][a-z]{2,4})?)[0-9]*\.rpa")
_LOCALES = {tag.casefold(): tag for tag in (
    "ar az bg bn ca cs da de el en es et fa fi fr he hi hr hu id it ja ko lt lv ms nl no pl pt ro ru "
    "sk sl sr sv th tr uk vi zh en-US en-GB es-ES es-MX ja-JP ko-KR pt-BR pt-PT zh-CN zh-TW zh-Hans zh-Hant"
).split()}
_LOCALES.update({
    "jp": "ja", "kr": "ko", "chs": "zh-Hans", "cht": "zh-Hant", "japanese": "ja", "english": "en",
    "korean": "ko", "chinese": "zh", "schinese": "zh-Hans", "tchinese": "zh-Hant", "german": "de",
    "spanish": "es", "russian": "ru", "french": "fr", "polish": "pl", "turkish": "tr",
    "italian": "it", "arabic": "ar", "thai": "th", "vietnamese": "vi", "portuguese": "pt",
    "brazilian": "pt-BR", "ukrainian": "uk", "indonesian": "id",
})
_LANGUAGE_SCRIPT = re.compile(r"_(" + "|".join(k.replace("-", "[-_]") for k in _LOCALES) + r")\.rpyc?\Z")
MAX_TRACK_FILES = 2048
_BUDGET = 64 * 1024**2
_MAX_SOURCE = 16 * 1024**2


def _compiled(header, version):
    if version in _LEGACY:
        # A zlib header is only a hint. The native reader checks exact EOF,
        # the source digest trailer, inert records and unlocked metadata.
        return (len(header) > 18 and header[0] == 0x78 and not header[1] & 32
                and int.from_bytes(header[:2], "big") % 31 == 0)
    return version in _DIALECTS and header.startswith(b"RENPY RPC2")


def _locale(token):
    return _LOCALES.get(token.replace("_", "-"))


def _track(name):
    """Return a path hint only. Unknown tl folders remain isolated."""
    if name.startswith("tl/"):
        key = name.split("/", 2)[1]
        return "tl/" + key, _locale(key)
    if match := _LANGUAGE_SCRIPT.search(name):
        return "suffix", _locale(match[1])
    return None, None


@dataclass
class Tracks:
    requested: str | None
    selected: str | None = None
    admitted: set[str] = field(default_factory=set)
    blocked: set[str] = field(default_factory=set)
    definitions: dict = field(default_factory=dict)
    actors: tuple[str, ...] = ()
    archived: set[str] = field(default_factory=set)


def language_variant(path: str, member: str | None = None, *, tracks=None) -> bool:
    lower = path.casefold()
    loose = not lower.endswith(".rpa")
    if not loose and member is None:
        return lower.startswith("game/tl/") or bool(_LANGUAGE_PACK.fullmatch(lower.rsplit("/", 1)[-1]))
    name = member.casefold() if member is not None else lower[5:]
    if tracks is not None:
        if loose and lower in tracks.blocked:
            return True
        if tracks.selected and name.endswith((".rpy", ".rpyc")):
            return not loose or lower not in tracks.admitted
    return _track(name)[0] is not None


def _assignments(source, keys):
    # Collect whole declarations only. Do not treat quoted lines, comments
    # or partial statements inside multiline expressions as version evidence.
    found = []
    branch = ""
    start = True
    for token in tokenize.generate_tokens(io.StringIO(source).readline):
        if token.type == tokenize.ERRORTOKEN:
            return []
        if token.type in (tokenize.INDENT, tokenize.DEDENT, tokenize.NL, tokenize.COMMENT):
            continue
        if start:
            line = token.line.rstrip()
            if token.start[1] == 0:
                branch = line
            if token.string in keys and re.match(r"[a-z_]+ *=", line.lstrip()):
                found.append((branch, line))
        start = token.type == tokenize.NEWLINE
    return found


def _dual_version(paths, declarations, revision):
    # Shared 7.x/8.x author trees pick their runtime through PY2. Require
    # exactly one complete bundled standard library, using filenames only.
    (guard, first), (otherwise, second) = declarations
    if guard != "if PY2:" or otherwise != "else:":
        return None
    values = []
    for line in (first, second):
        parts = _TUPLE.fullmatch(line.removeprefix("    "))
        if not parts:
            return None
        values.append(parts[1].replace(" ", "").replace(",", ".") + revision)
    if tuple(values) not in {("7.5.3.22090809", "8.0.3.22090809"), ("7.4.11.2266", "8.0.0.2266")}:
        return None
    libs = {p.split("/")[1] for p in paths if p.startswith("lib/python")}
    if len(libs) != 1:
        return None
    lib, = libs
    if lib == "python2.7":
        slot, extension, opposite = 0, ".pyo", "lib/py3-"
    elif re.fullmatch(r"python3\.[0-9]{1,2}", lib):
        slot, extension, opposite = 1, ".pyc", "lib/py2-"
    else:
        return None
    if any(p.startswith(opposite) for p in paths):
        return None
    if all(f"lib/{lib}/{stem}{extension}" in paths for stem in ("os", "site", "types")):
        return values[slot]
    return None


def runtime(paths, metadata: dict[str, bytes] | None) -> str | None:
    if not metadata:
        return None
    try:
        init = metadata.get(_INIT, b"")[:65536].decode("utf-8-sig")
        witness = metadata.get(_VERSION, b"")[:65536].decode("utf-8-sig")
        tuples = _assignments(init, {"version_tuple"})
        revisions = _assignments(witness, {"vc_version", "version"})
    except (UnicodeError, tokenize.TokenError, SyntaxError):
        return None
    if not tuples or len(revisions) != 1:
        return None
    build = revisions[0][1]
    declaration = tuples[0][1]
    revision = _BUILD.fullmatch(build)
    if len(tuples) == 2 and revision:
        version = _dual_version(paths, tuples, revision[1])
    elif len(tuples) != 1:
        return None
    elif (parts := _TUPLE.fullmatch(declaration)) and revision:
        version = parts[1].replace(" ", "").replace(",", ".") + revision[1]
    elif (declaration == 'version_tuple = VersionTuple(*(int(i) for i in version.split(".")))'
          and (release := _RELEASE.fullmatch(build))):
        version = release[2]
    else:
        return None
    if version not in _DIALECTS and version not in _LEGACY:
        return None
    opposite = ("lib/python2.", "lib/py2-") if version.startswith("8.") else ("lib/python3.", "lib/py3-")
    return None if any(p.startswith(opposite) for p in paths) else version


def _version(metadata, paths=()):
    return runtime(paths, metadata)


def interested(path: str) -> bool:
    path = path.casefold()
    return (path.startswith("game/") and not path.startswith(("game/cache/", "game/saves/"))
            and path.endswith((".rpa", ".rpy", ".rpyc", *_RASTERS)))


def candidates(path: str, header: bytes, paths: frozenset[str],
               metadata: dict[str, bytes] | None = None,
               runtime: str | None = "", tracks=None) -> tuple[Container, ...]:
    if not interested(path) or _INIT not in paths:
        return ()
    lower = path.casefold()
    if language_variant(path, tracks=tracks):
        return ()
    version = _version(metadata, paths) if runtime == "" else runtime
    if lower.endswith(".rpa"):
        match = _HEADER.match(header)
        if not match or not 34 <= int(match[1], 16) <= 16 * 1024**3 - 8:
            return ()
        if version not in _DIALECTS and version not in _LEGACY:
            return ()
        if version.startswith("8."):
            return (Container("vn_renpy_container:rpa3", {"variant": "rpa-3.0-single-segment-data-v1"}),)
        return (Container("vn_renpy_container:rpa3-py2", {"variant": "rpa-3.0-python2-single-segment-v1"}),)
    if lower.endswith(".rpyc") and (lower[:-1] in paths or not _compiled(header, version)):
        return ()
    return (Container("vn_renpy_container:loose", {"member_name": path[5:]}),)


def member_candidate(path: str, member: str) -> bool:
    if not interested(path):
        return False
    if path.casefold().endswith(".rpa"):
        return member.casefold().endswith((".rpyc", *_RASTERS))
    return path[5:] == member


_DEFINE = re.compile(
    r"define +([A-Za-z_][A-Za-z_0-9]{0,63}) *= *Character\( *"
    r"""(?:"[^"\\\[\]{}\r\n]{1,256}"|'[^'\\\[\]{}\r\n]{1,256}') *"""
    r"(?:,[^()\r\n]{0,2048})?\) *(?:#.*)?")
_RESERVED = frozenset((
    "label translate menu python init screen style transform image define default "
    "if elif else while return jump call scene show hide with voice play stop pause "
    "pass window nvl old new extend"
).split())


_ASSIGN = re.compile(r"(?:define|default)\s+([A-Za-z_][A-Za-z_0-9]{0,63})\s*=")
_TRANSLATE = re.compile(r"translate ([A-Za-z_][A-Za-z_0-9]*) [A-Za-z_][A-Za-z_0-9]*: *(?:#.*)?")
_RELEVANT = re.compile(rb"(?m)^(?:define|default|translate)\b")


def _facts(data, check):
    """Whole top-level declarations only. Strings and Python blocks are never evaluated."""
    data = data.removeprefix(b"\xef\xbb\xbf")
    if not _RELEVANT.search(data):
        return {}, set()
    definitions, languages = {}, set()
    start = True
    try:
        stream = io.StringIO(data.decode("utf-8"))
        for i, token in enumerate(tokenize.generate_tokens(stream.readline)):
            if not i % 4096:
                check()
            if token.type in (tokenize.INDENT, tokenize.DEDENT, tokenize.NL, tokenize.COMMENT):
                continue
            if start and token.start[1] == 0:
                if token.string in ("define", "default"):
                    line = token.line.rstrip()
                    match = _ASSIGN.match(line)
                    if match and match[1] not in _RESERVED:
                        key = match[1]
                        static = bool(_DEFINE.fullmatch(line)) and not re.search(r"\bdynamic\s*=", line)
                        # A conflicting declaration must also veto the original
                        # when both assignments live in the same file.
                        if key in definitions and (static or definitions[key] is not False):
                            definitions[key] = None
                        else:
                            definitions[key] = static
                elif token.string == "translate":
                    block = _TRANSLATE.fullmatch(token.line.rstrip())
                    languages.add(block[1] if block else None)
            if len(definitions) > 2048 or len(languages) > 64:
                raise GameAssetError("limit", "Excessive Ren'Py declarations")
            start = token.type == tokenize.NEWLINE
    except (UnicodeError, tokenize.TokenError, SyntaxError):
        return {}, {None}
    return definitions, languages


def _characters(data: bytes) -> set[str]:
    definitions, _ = _facts(data, lambda: None)
    return {key for key, valid in definitions.items() if valid}


def dependency_path(path):
    try:
        member_name(path)
    except (GameAssetError, UnicodeError):
        return False
    return interested(path) and path.casefold().endswith(".rpy")


def _scripts(paths):
    for key in paths:
        if not interested(key):
            continue
        if key.endswith(".rpa"):
            if key.startswith("game/tl/"):
                yield key, *_track(key[5:])
                continue
            pack = _LANGUAGE_PACK.fullmatch(key.rsplit("/", 1)[-1])
            if pack:
                yield key, "pack", _locale(pack[1])
        elif key.endswith((".rpy", ".rpyc")) and not (key.endswith(".rpyc") and key[:-1] in paths):
            yield key, *_track(key[5:])


def prepare(root, paths, source_locale, result, check):
    """Resolve language evidence and collect declarations before reading any dialogue."""
    tracks = Tracks(source_locale)
    pairs = defaultdict(lambda: defaultdict(list))
    scripts = []
    for key, family, language in _scripts(paths):
        check()
        if language:
            result.languages.add(language)
            if source_locale == language:
                tracks.selected = language
        if key.endswith(".rpy") and (not family or language and language == source_locale):
            scripts.append((key, family))
        if family == "suffix":
            stem = key[:_LANGUAGE_SCRIPT.search(key).start()]
            pairs[stem][language].append(key)
    if len(scripts) > MAX_TRACK_FILES:
        raise GameAssetError("limit", "Too many loose Ren'Py scripts")
    candidates = set()
    if tracks.selected:
        for group in pairs.values():
            matches = group.get(tracks.selected, ())
            if len(matches) == 1 and len(group) > 1:
                candidates.add(matches[0])
            elif len(matches) > 1:
                result.issues["ambiguous"] += 1
    families = set()
    remaining = _BUDGET
    assignments = 0
    for key, family in scripts:
        check()
        if family == "suffix" and key not in candidates:
            continue
        path = paths[key]
        if not dependency_path(path):
            raise GameAssetError("member_name", "Invalid Ren'Py source path")
        with open_readonly(root, path) as stream:
            identity = dict(file_identity(stream))
            if result.dependencies.setdefault(path, identity) != identity:
                raise GameAssetError("source_changed", "Ren'Py declaration file changed")
            size = identity["size"]
            if size > min(_MAX_SOURCE, remaining):
                raise GameAssetError("limit", "Ren'Py declaration scan exceeds budget")
            remaining -= size
            raw = stream.read(size + 1)
            if len(raw) != size or file_identity(stream) != identity:
                raise GameAssetError("source_changed", "Ren'Py declaration file changed")
        definitions, blocks = _facts(raw, check)
        if family:
            if family.startswith("tl/"):
                # The actual Ren'Py block name must match the directory, not
                # merely an alias for the same language. Never edit base labels.
                folder = path.split("/")[2]
                if blocks != {folder} or re.search(rb"(?m)^label\b", raw.removeprefix(b"\xef\xbb\xbf")):
                    result.issues["track_unavailable"] += 1
                    continue
            elif blocks:
                result.issues["track_unavailable"] += 1
                continue
            families.add(family)
            tracks.admitted.add(key)
        elif blocks and blocks != {"None"}:
            tracks.blocked.add(key)
            continue
        if definitions:
            assignments += len(definitions)
            if assignments > 16384:
                raise GameAssetError("limit", "Too many Ren'Py assignments")
            tracks.definitions[normalize("NFC", key[5:])] = definitions
    if len(families) > 1:
        tracks.admitted.clear()
        result.issues["ambiguous"] += 1
    return tracks


def observe_members(path, members, tracks, result):
    """Packed language variants remain hints until a writer qualifies the track."""
    if not path.casefold().endswith(".rpa"):
        return
    for entry in members:
        name = entry.name.casefold()
        if not name.endswith((".rpy", ".rpyc")):
            continue
        family, tag = _track(name)
        if family and tag:
            result.languages.add(tag)
            tracks.archived.add(tag)


def finalize(tracks, conflicts, result):
    """A competing physical owner invalidates the entire character declaration."""
    if tracks.requested in tracks.archived and not tracks.selected:
        tracks.selected = tracks.requested
    if tracks.selected and not tracks.admitted and not result.issues["track_unavailable"]:
        result.issues["track_unavailable"] = 1
    known, collisions = set(), set()
    owners = Counter()
    for name, definitions in tracks.definitions.items():
        owners.update(definitions.keys())
        for key, valid in definitions.items():
            if valid is None:
                collisions.add(key)
            elif valid:
                known.add(key)
                if name in conflicts:
                    collisions.add(key)
    collisions.update(key for key in known if owners[key] > 1)
    if collisions:
        result.issues["character_conflict"] += len(collisions)
    actors = known - collisions
    if len(actors) > 256:
        raise GameAssetError("limit", "Ren'Py character list exceeds the native codec limit")
    tracks.actors = tuple(sorted(actors))


def source_locales(sources):
    evidence = {_track(source.name.casefold()[5:]) for source in sources
                if any(rule.kind == "dialogue" for rule in source.rules)}
    if evidence == {(None, None)}:
        return None
    if len(evidence) == 1:
        family, tag = next(iter(evidence))
        if tag and family and all(source.name.casefold().endswith(".rpy") for source in sources
                                  if any(rule.kind == "dialogue" for rule in source.rules)):
            return (tag,)
    raise GameAssetError("lineage", "Ren'Py language tracks cannot be mixed")


def binding(path: str, member: str, data: bytes, names: frozenset[str],
            metadata: dict[str, bytes] | None = None, runtime: str | None = "", tracks=None) -> Binding | None:
    if not member_candidate(path, member):
        return None
    name = member.casefold()
    if language_variant(path, member, tracks=tracks):
        return None
    if name.endswith(".rpyc"):
        version = _version(metadata) if runtime == "" else runtime
        if _compiled(data, version):
            dialect = _DIALECTS.get(version, "unlocked-literals-v1")
            return Binding("dialogue", "vn_renpy_container:rpyc-editable",
                           {"variant": f"rpyc-{version}-{dialect}"})
    elif name.endswith(".rpy") and b"\0" not in data:
        identifiers = _characters(data) if tracks is None else set(tracks.actors)
        if tracks is None and metadata and path.casefold() != _SCRIPT:
            identifiers.update(_characters(metadata.get(_SCRIPT, b"")))
        if len(identifiers) <= 256:
            return Binding("dialogue", "vn_renpy_container:rpy",
                           {"variant": "rpy-8.0.3-source-literals-v1", "characters": sorted(identifiers)})
    elif name.endswith(".png") and data.startswith(b"\x89PNG\r\n\x1a\n"):
        return Binding("image", "vn_renpy_container:raster", {"format": "png"})
    elif name.endswith(".webp") and data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return Binding("image", "vn_renpy_container:raster", {"format": "webp"})
    return None
