"""Opt-in recognition of a single plain Amaterasu archive, separate from RIO."""
from dataclasses import replace

from scriptneko.formats import FormatError

from .model import Binding, Container

ENGINE = "Amaterasu AMI"
PLUGIN_IDS = ("vn_rugp",)
LATIN_MAP = "neko-latin-pl-tr-v1"

# File names from the DVD's Setup.ini. These are layout hints, never
# version checks. They must not be used to open the base game's files.
_DVD_RIO = "マブラヴ11.rio"
_DVD_CORE = frozenset({_DVD_RIO, _DVD_RIO + ".ici", "rugp.exe", "rvmm.dll", "vm60.dll"})
_DVD_SETUP = frozenset({"setup.ini", "setup.exe"})
_DVD_INSTALLED = frozenset({"マブラヴ11.exe", "plugins/mlhookv2.rpo"})
DVD_MARKERS = _DVD_CORE | _DVD_SETUP | _DVD_INSTALLED | {_DVD_RIO + ".002"}


def dvd_layout(paths):
    """Recognize the Extra disc or an installed DVD root, never Steam or a mixed RIO tree."""
    return (_DVD_CORE.issubset(paths)
            and (_DVD_SETUP.issubset(paths) or not _DVD_INSTALLED.isdisjoint(paths))
            and not any(p.endswith(".rio") and p != _DVD_RIO for p in paths))


def latin_binding(binding, raw, formats):
    """Always inspect original text as plain CP932 before reserving font slots."""
    doc = formats.parse(binding.codec_id, raw, binding.config)
    if any(any("\ue200" <= char <= "\ue223" for char in unit.source) for unit in doc.units):
        raise FormatError("encoding", "Amaterasu script already uses the reserved font slots")
    return replace(binding, config=dict(binding.config, glyph_map=LATIN_MAP))


def interested(path):
    return path.rsplit("/", 1)[-1].casefold() == "data.ami"


def candidates(path, header, paths):
    if interested(path) and header.startswith(b"AMI\0"):
        return (Container("vn_rugp:ami", {"variant": "amaterasu-ami-v1"}),)
    return ()


def member_candidate(path, member):
    return interested(path) and member.endswith((".scr", ".grp"))


def binding(path, member, data, names):
    if not member_candidate(path, member):
        return None
    if member.endswith(".scr") and data.startswith(b"SCR\0"):
        return Binding("dialogue", "vn_rugp:scr", {"variant": "amaterasu-scr-v1", "encoding": "cp932"})
    if member.endswith(".grp") and data.startswith(b"GRP\0"):
        return Binding("image", "vn_rugp:grp", {"variant": "amaterasu-grp-bgra32-v1"})
    return None
