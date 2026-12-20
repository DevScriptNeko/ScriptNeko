"""Identify known-incompatible filesystems without weakening identity checks."""
from pathlib import Path
import os
import re
import sys


def is_exfat(name):
    """Recognize Linux's native and explicitly named FUSE drivers only."""
    return isinstance(name, str) and name.casefold() in ('exfat', 'fuse.exfat')


def _existing_ancestor(path):
    path = Path(path).absolute()
    while not path.exists() and path != path.parent:
        path = path.parent
    return path


def _linux_filesystem(path, mountinfo):
    """Choose the deepest matching mount, including escaped mount names."""
    path = os.path.realpath(path)
    best = None
    for line in mountinfo.splitlines():
        before, separator, after = line.partition(' - ')
        fields, filesystem = before.split(), after.split()
        if not separator or len(fields) < 5 or not filesystem:
            continue
        mount = re.sub(r'\\([0-7]{3})', lambda match: chr(int(match[1], 8)), fields[4])
        if path != mount and not path.startswith(mount.rstrip('/') + '/'):
            continue
        if best is None or len(mount) > best[0]:
            best = (len(mount), filesystem[0])
    return best[1] if best else None


def filesystem_name(path):
    """Return the observed type, or None when the platform cannot identify it.

    The caller must retain all normal security checks even for known filesystems.
    """
    path = _existing_ancestor(path)
    if sys.platform == 'win32':
        import ctypes
        from ctypes import wintypes
        try:
            kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        except (OSError, AttributeError):
            return None
        volume = ctypes.create_unicode_buffer(32768)
        name = ctypes.create_unicode_buffer(256)
        get_path = kernel.GetVolumePathNameW
        get_path.argtypes = (wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD)
        get_path.restype = wintypes.BOOL
        get_info = kernel.GetVolumeInformationW
        get_info.argtypes = (wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD,
                             ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(wintypes.DWORD),
                             ctypes.POINTER(wintypes.DWORD), wintypes.LPWSTR, wintypes.DWORD)
        get_info.restype = wintypes.BOOL
        if get_path(str(path), volume, len(volume)) and get_info(volume.value, None, 0, None, None, None, name, len(name)):
            return name.value
        return None
    if sys.platform.startswith('linux'):
        try:
            return _linux_filesystem(str(path), Path('/proc/self/mountinfo').read_text(encoding='utf-8'))
        except OSError:
            return None
    return None
