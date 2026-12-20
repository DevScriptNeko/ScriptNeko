"""Portable storage names and containment, independent of HTTP."""
import ntpath
import stat
from pathlib import Path, PureWindowsPath
from scriptneko.text import unicode_text


def components(value):
    if not unicode_text(value) or not value or '\x00' in value:
        raise ValueError('Invalid relative path')
    normalized = value.replace('\\', '/')
    if normalized.startswith('/') or PureWindowsPath(value).drive:
        raise ValueError('Absolute paths are not allowed')
    parts = normalized.split('/')
    if any(p in {'', '.', '..'} or ':' in p or p.endswith((' ', '.')) for p in parts):
        raise ValueError('Invalid relative path')
    if any(ntpath.isreserved(p) for p in parts):
        raise ValueError('Reserved path name')
    return parts


def is_link_or_junction(path):
    """Check both kinds of links in one non-following filesystem query."""
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    return (stat.S_ISLNK(info.st_mode) or
            getattr(info, 'st_reparse_tag', None) in (0xA0000003, 0xA000000C))  # mount point / symlink


def within(root, *names):
    root = Path(root).absolute()
    target = root
    for name in names:
        for component in components(name):
            target = target / component
            if is_link_or_junction(target):
                raise ValueError('Linked paths are not allowed')
    if not target.resolve().is_relative_to(root.resolve()):
        raise ValueError('Path outside project')
    return target
