"""Bounded filename hints for the picker; never fingerprint or import authority."""
from time import monotonic

from scriptneko.game_assets.packages import profile_files
from scriptneko.game_library.inventory import list_relative_files
from scriptneko.game_library.paths import GameLibraryPathError

MAX_HINT_PROFILES = 512
MAX_HINT_SOURCES = 32768
MAX_HINT_VISITS = 100000
MAX_HINT_SECONDS = 5


class _BudgetExceeded(Exception):
    pass


def recipe_hints(installations, profiles, *, authorize, clock=monotonic, anchors=()):
    """Return filename hints without reading installed file content.

    A candidate means all declared source names occur below one common root.
    A bundled hint means only a shipped profile's lookup path was found.
    It does not assert a matching edition, available codec or source digest.
    A limited, unsafe or changed inventory remains unchecked, never no-match.
    The canonical selected-installation detection still performs every check.
    """
    profiles = tuple(profiles)
    complete = len(profiles) <= MAX_HINT_PROFILES
    sources, total_sources = [], 0
    for profile in profiles[:MAX_HINT_PROFILES]:
        names = tuple(item.name.casefold() for item in profile_files(profile))
        if total_sources + len(names) > MAX_HINT_SOURCES:
            complete = False
            break
        sources.append(names)
        total_sources += len(names)
    first_names = {names[0] for names in sources if names}
    bundled = frozenset(name.casefold() for name in anchors)
    deadline, visits, last_authorized = clock() + MAX_HINT_SECONDS, 0, 0

    def check():
        nonlocal visits, last_authorized
        visits += 1
        now = clock()
        if visits > MAX_HINT_VISITS or now > deadline:
            raise _BudgetExceeded
        if now - last_authorized >= .5:
            authorize()
            last_authorized = now

    result = []
    for installation in installations:
        if not sources and not bundled and complete:
            result.append('none')
            continue
        try:
            check()
            inventory = list_relative_files(installation.root, max_files=20000,
                                            max_depth=32, check=check)
            available, roots = set(), {}
            hinted = False
            for name in inventory:
                check()
                name = name.casefold()
                available.add(name)
                parts = name.split('/')
                for offset in range(len(parts)):
                    suffix = '/'.join(parts[offset:])
                    if suffix in bundled:
                        hinted = True
                    if suffix in first_names:
                        roots.setdefault(suffix, set()).add('/'.join(parts[:offset]))
            matched = False
            for names in sources:
                check()
                if not names:
                    continue
                for prefix in roots.get(names[0], ()):
                    base = prefix + '/' if prefix else ''
                    found = True
                    for name in names:
                        check()
                        if base + name not in available:
                            found = False
                            break
                    if found:
                        matched = True
                        break
                if matched:
                    break
            result.append('candidate' if matched else 'bundled' if hinted else 'none' if complete else 'unchecked')
        except (GameLibraryPathError, OSError, _BudgetExceeded):
            result.append('unchecked')
    authorize()
    return tuple(result)
