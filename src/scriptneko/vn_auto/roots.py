# SPDX-License-Identifier: GPL-3.0-only
"""Bounded layout routing. Only a separate native trial may produce a plan."""
import json
import re
import struct

from scriptneko.game_library.paths import file_identity, open_readonly
from . import (amaterasu, extras_artemis, extras_bgi, extras_entis, extras_neko,
               hunex, kirikiri, loose_moon, loose_rpg, mes, ons, ons_text, renpy, tyrano)

MAX_DEPTH = 3
MAX_PROBES = 64
_MAX_HEADER = 2 * 1024**2
_ANCHORS = {
    'renpy/__init__.py': renpy, 'resources/app.asar': tyrano,
    'data/system.json': loose_rpg, 'sysprg.arc': extras_bgi, 'advdata/voice.dat': mes,
    'scripts.nkpack': extras_neko, 'script.noa': extras_entis, 'lang.dat': loose_moon,
    'iarsys64.dll': extras_artemis, 'steamforartemis.dll': extras_artemis,
    'artemissteam_achievements64.dll': extras_artemis,
}
_AMBIGUOUS = (ons, ons_text, kirikiri, hunex, amaterasu)
_TEXT = re.compile(rb'[\t\r\n -~]*')


def hints(paths, engines):
    plain = any(ons_text.marker(p) for p in paths)
    return [engine for engine in engines
            if (engine is not renpy or 'renpy/__init__.py' in paths)
            and (not hasattr(engine, 'matches') or engine.matches(paths))
            and (engine is not ons_text or plain)
            and (engine is not ons or not plain or any(p.rsplit('/', 1)[-1] == '0.utf' for p in paths))
            and any(engine.interested(p) for p in paths)]


def _anchors(paths, check):
    from .catalogue import package_anchor
    # Index a bounded number of trailing path components per file. Never
    # walk a second directory tree or follow links found in a package.
    found = {}
    for i, (key, path) in enumerate(paths.items()):
        if i % 256 == 0:
            check()
        parts = key.split('/', MAX_DEPTH + 4)
        for depth in range(min(MAX_DEPTH + 2, len(parts))):
            tail = '/'.join(parts[depth:])
            engine = _ANCHORS.get(tail)
            if engine is loose_rpg and depth and parts[depth-1] == 'www':
                depth -= 1
            if depth > MAX_DEPTH:
                continue
            if not engine and not package_anchor(key, tail, paths):
                continue
            prefix = '/'.join(path.split('/')[:depth])
            found.setdefault(prefix, set()).add(engine)
            if len(found) > MAX_PROBES:
                return None
    return found


def _unique(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError
        result[key] = value
    return result


def _launcher(stream, check):
    """Only rule out a launcher with a complete ordinary ASAR directory."""
    header = stream.read(16)
    if len(header) != 16:
        return False
    framing, size, payload, length = struct.unpack('<4I', header)
    if (framing != 4 or size != payload + 4 or size != 8 + (length + 3) // 4 * 4
            or not 2 <= length <= _MAX_HEADER):
        return False
    raw = stream.read(length)
    if len(raw) != length:
        return False
    try:
        index = json.loads(raw.decode('utf-8'), object_pairs_hook=_unique)
    except (ValueError, RecursionError):
        return False
    files = index.get('files') if isinstance(index, dict) and len(index) == 1 else None
    if not isinstance(files, dict) or not files:
        return False
    # A launcher may have its own packages, scripts and fonts. Verify a
    # bounded complete tree without reading any of their contents.
    if 'package.json' not in files or not {'index.html', 'launcher.html'}.intersection(files):
        return False
    if stream.read(size - 8 - length) != bytes(size - 8 - length):
        return False
    end = stream.seek(0, 2) - 8 - size
    pending, spans, nodes = [(files, 0)], [], 0
    while pending:
        directory, depth = pending.pop()
        names = set()
        for name, item in directory.items():
            nodes += 1
            if nodes % 128 == 0:
                check()
            key = name.casefold()
            if (nodes > 8192 or key in names or key in ('tyrano', 'scenario', 'config.tjs', '.', '..')
                    or key.endswith(('.ks', '.tjs')) or not key or any(c in key for c in '/\\\0')
                    or not isinstance(item, dict)):
                return False
            names.add(key)
            if set(item) == {'files'}:
                if (depth >= 16 or not isinstance(item['files'], dict)
                        or not depth and key in ('package.json', 'index.html', 'launcher.html')):
                    return False
                pending.append((item['files'], depth + 1))
                continue
            if (set(item) != {'size', 'offset'} or type(item['size']) is not int or item['size'] <= 0
                    or not isinstance(item['offset'], str) or not re.fullmatch(r'0|[1-9][0-9]{0,18}', item['offset'])):
                return False
            spans.append((int(item['offset']), item['size']))
    cursor = 0
    for start, count in sorted(spans):
        if start != cursor:
            return False
        cursor += count
    return cursor == end


def competitor(key):
    return (tyrano.interested(key) or key.count('/') <= MAX_DEPTH + 1 and key.casefold().endswith('/resources/app.asar')
            or kirikiri.interested(key) or hunex.interested(key))


def _incidental(root, names, engine, result, check):
    # An unrecognized binary or a truncated header is never a negative match.
    if engine not in (tyrano, kirikiri, hunex) or len(names) + len(result.dependencies) > MAX_PROBES:
        return False
    seen = {}
    for path in names:
        check()
        with open_readonly(root, path) as stream:
            seen[path] = dict(file_identity(stream))
            if engine is tyrano:
                if not _launcher(stream, check):
                    return False
            else:
                head = stream.read(1025)
                marker = b'XP3' if engine is kirikiri else b'HUNEXGGEFA10'
                if head and (len(head) > 1024 or marker.startswith(head) or head.startswith(marker)
                             or not _TEXT.fullmatch(head)):
                    return False
    result.dependencies.update(seen)
    return True


def _positive(root, paths, engine, check):
    """Dropping a decoy still requires evidence for the remaining candidate."""
    if engine is renpy:
        return any(renpy.interested(p) and p.endswith(('.rpa', '.rpy', '.rpyc')) for p in paths)
    if engine is tyrano:
        return 'version' in paths
    if engine not in (ons, ons_text, hunex, kirikiri):
        return hasattr(engine, 'matches')
    attempts = 0
    for path in paths.values():
        if not engine.interested(path):
            continue
        if engine in (ons, ons_text) and not path.casefold().endswith(('.utf', '.txt')):
            continue
        if attempts >= MAX_PROBES:
            break
        attempts += 1
        check()
        with open_readonly(root, path) as stream:
            if engine.candidates(path, stream.read(65536), paths.keys()):
                return True
    return False


def route(root, paths, engines, result, check):
    """Return one scope, never combine independent nested installations."""
    anchors = _anchors(paths, check)
    if anchors is None:
        result.issues['limit'] += 1
        return None
    scopes = {prefix: {} for prefix in anchors if prefix}
    if scopes:
        for i, path in enumerate(paths.values()):
            if i % 256 == 0:
                check()
            parts = path.split('/')
            for depth in range(1, min(len(parts), MAX_DEPTH + 1)):
                folder = '/'.join(parts[:depth])
                if folder in scopes:
                    local = '/'.join(parts[depth:])
                    scopes[folder][local.casefold()] = local
    matches = {}
    top = hints(paths, engines)
    for prefix, local in scopes.items():
        check()
        expected = anchors[prefix]
        # www is part of the RPG Maker layout. Ren'Py needs script evidence
        # as well as a runtime, not an isolated developer tool or cache.
        found = [e for e in hints(local, engines) if e in expected and (
            e is not renpy or any(renpy.interested(p) and p.endswith(('.rpa', '.rpy', '.rpyc')) for p in local))]
        if (found == [tyrano] and None not in expected and len(scopes) == 1
                and _incidental(root, [prefix + '/' + local['resources/app.asar']], tyrano, result, check)):
            continue
        if found or None in expected:
            matches[prefix] = found
    if matches:
        all_candidates = set(top)
        for found in matches.values():
            all_candidates.update(found)
        prefix = next(iter(matches))
        # Flat archive handlers may already see files inside the wrapper.
        # Reject any rival outside it, including a separate top-level package.
        if (len(matches) > 1 or None in anchors.get('', ()) or
                any(e not in _AMBIGUOUS and e is not loose_moon or
                    any(e.interested(p) and not p.startswith(prefix.casefold() + '/') for p in paths)
                    for e in top) or any(amaterasu.interested(p) for p in paths)):
            result.candidates_engines = tuple(sorted(e.ENGINE for e in all_candidates))
            result.issues['nested_roots'] += 1
            return None
        result.nested = True
        result.subroot = prefix
        root = root.joinpath(*prefix.split('/'))
        paths = scopes[prefix]
        top = hints(paths, engines)
    package = None in anchors.get(result.subroot, ())
    if len(top) > 1 or package and top:
        result.candidates_engines = tuple(e.ENGINE for e in top)
        remaining = [e for e in top if not _incidental(
            root, [p for p in paths.values() if e.interested(p)], e, result, check)]
        if package and remaining:
            result.issues['ambiguous'] += 1
            return None
        if ((not remaining and package)
                or (len(remaining) == 1 and _positive(root, paths, remaining[0], check))):
            top = remaining
            result.candidates_engines = ()
    if len(top) > 1:
        result.issues['ambiguous'] += 1
        return None
    if top == [extras_bgi] and extras_bgi.mixed_layout(paths):
        result.candidates_engines = (extras_bgi.ENGINE,)
        result.issues['ambiguous'] += 1
        return None
    if top and top[0] in _AMBIGUOUS and len({p.rpartition('/')[0] for p in paths if top[0].interested(p)}) > 1:
        result.candidates_engines = (top[0].ENGINE,)
        result.issues['ambiguous'] += 1
        # A known split layout merits a metadata warning, never a choice
        # of load order. Leave arbitrary sibling installations unopened.
        if (top[0] is not kirikiri or 'data.xp3' not in paths
                or {p.rpartition('/')[0] for p in paths if kirikiri.interested(p)} != {'', 'arc'}):
            return None
    return root, paths, top[0] if top else None
