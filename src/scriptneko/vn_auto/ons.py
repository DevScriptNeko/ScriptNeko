"""Static hints for plain Ponscripter scripts and NSA/SAR image archives.

The format and archive codecs still need to validate the entire source. An
opaque script is only a sibling marker. Never interpret it or infer speakers.
"""

import re
import struct

from .model import Binding, Container
from . import ons_tracks

ENGINE = "ONScripter"
PLUGIN_IDS = ("vn_ponscripter",)
ACCEPTS_SOURCE = True
source_locales = ons_tracks.source_locales

_ARCHIVE = re.compile(r"arc[0-9]{0,3}\.(?:nsa|sar)")
_SCRIPTS = ("0.utf", "0.txt", "00.txt", "nscript.dat", "pscript.dat")
# The strict native JPEG writer cannot generally preserve a pixel edit.
_RASTERS = (".png", ".bmp", ".webp")
_DEFINE = re.compile(rb"(?mi)^[ \t]*\*define[ \t]*\r?$")
_GAME = re.compile(rb"(?m)^[ \t]*game[ \t]*\r?$")
_START = re.compile(rb"(?mi)^[ \t]*\*(start)[ \t]*\r?$")
_TEXTGOSUB = re.compile(rb"(?m)^[ \t]*textgosub[ \t]+\*[A-Za-z_0-9]+[ \t]*\r?$")
_ENGLISH = re.compile(rb"(?m)^[ \t]*langen\^")
_CLICK = re.compile(rb'(?m)^[ \t]*clickstr[ \t]+""[ \t]*,[ \t]*2[ \t]*\r?$')
_CARET = re.compile(rb"(?m)^[ \t]*\^")
_LANGUAGE = re.compile(rb"(?mi)^[ \t]*lang[a-z]+\b")


def interested(path: str) -> bool:
    filename = path.rsplit("/", 1)[-1].casefold()
    return filename == "0.utf" or bool(_ARCHIVE.fullmatch(filename))


def _archive(header: bytes, sar: bool) -> Container | None:
    # NSA and SAR have no unique magic. Check complete records present in
    # the probe window before dispatching to the strict full index reader.
    if len(header) < 6:
        return None
    count, base = struct.unpack_from(">HI", header)
    stride = 9 if sar else 14
    if not count or not 6 + count * (stride + 1) <= base <= 32 * 1024**2:
        return None
    pos, methods, byte_names = 6, set(), False
    limit = min(base, len(header))
    for _ in range(count):
        end = header.find(b"\0", pos, min(limit, pos + 1025))
        if end < 0 or end + stride > limit:
            if limit == base or (end < 0 and limit - pos >= 1025):
                return None
            break
        if end == pos:
            return None
        try:
            header[pos:end].decode("cp932")
        except UnicodeDecodeError:
            byte_names = True
        methods.add(0 if sar else header[end + 1])
        pos = end + stride
    if not methods:
        return None
    if sar:
        return None if byte_names else Container("vn_ponscripter:sar", {"variant": "plain-sar-raw-v1"})
    if byte_names:
        if methods != {0}:
            return None
        return Container("vn_ponscripter:nsa-stored-ordinal", {"variant": "nsa-stored-ordinal-byte-names-v1"})
    if methods <= {0, 1, 2} and methods != {0}:
        return Container("vn_ponscripter:nsa-spb-lzss", {"variant": "plain-nsa-spb-lzss-v1"})
    if methods <= {0, 4}:
        if methods == {0} and limit == base:
            return Container("vn_ponscripter:nsa", {"variant": "plain-nsa-raw-v1"})
        # The NBZ reader also validates method zero in a partially seen index.
        return Container("vn_ponscripter:nsa-nbz", {"variant": "plain-nsa-nbz-bzip2-v1"})
    return None


def candidates(path: str, header: bytes, paths: frozenset[str], *, source_locale=None, result=None) -> tuple[Container, ...]:
    if not interested(path):
        return ()
    prefix, _, filename = path.casefold().rpartition("/")
    directory = prefix + "/" if prefix else ""
    if filename == "0.utf":
        if any(directory + name in paths for name in _SCRIPTS[1:]):
            return ()  # Competing entry points need an explicit edition.
        if b"\0" in header or not _DEFINE.search(header.removeprefix(b"\xef\xbb\xbf")):
            return ()
        return (Container("vn_ponscripter:loose", {"member_name": path.rsplit("/", 1)[-1]}),)
    if not any(directory + name in paths for name in _SCRIPTS):
        return ()
    container = _archive(header, filename.endswith(".sar"))
    return (container,) if container else ()


def member_candidate(path: str, member: str) -> bool:
    if not interested(path):
        return False
    if path.rsplit("/", 1)[-1].casefold() == "0.utf":
        return member == path.rsplit("/", 1)[-1]
    # Some stored ordinal aliases and native names lack a suffix. Only
    # recognizable raster headers qualify them for a full decode.
    return member.casefold().endswith(_RASTERS) or "." not in member.rsplit("/", 1)[-1]


def _script(data: bytes, source_locale=None, result=None) -> Binding | None:
    if not data or len(data) > 16 * 1024**2 or b"\0" in data:
        return None
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return None
    data = data.removeprefix(b"\xef\xbb\xbf")
    define = _DEFINE.search(data)
    call = _TEXTGOSUB.search(data)
    game = _GAME.search(data)
    start = _START.search(data)
    if not (define and call and game and start and define.start() < call.start() < game.start() < start.start()):
        return None
    if _ENGLISH.search(data, start.end()):
        return Binding("dialogue", "vn_ponscripter:umineko-wh-en", {
            "variant": "umineko-wh-en-literal-hash-v1", "encoding": "utf-8", "source_language": "en",
        })
    # Only plain literals in the authored *start section, with the exact
    # click binding required by the codec. Menu arguments remain opaque.
    if (_CLICK.search(data, define.end(), game.start()) and _CARET.search(data, start.end())
            and not _LANGUAGE.search(data)):
        sections = [{"start_label": start[1].decode("ascii"), "end_label": None}]
        if ons_tracks.marked(data):
            sections = ons_tracks.select(data, source_locale, result)
            if not sections:
                return None
        return Binding("dialogue", "vn_ponscripter:plain-caret-literals", {
            "variant": "plain-ponscripter-textgosub-label-spans-v1",
            "encoding": "utf-8", "sections": sections,
        })
    return None


def _bitmap(data: bytes) -> Binding:
    # Explicit producer variants that count or leave an advisory size for
    # exactly two trailing bytes. The codec validates the complete header.
    size, _, offset, dib, width, height, planes, bits, compression, hint = struct.unpack_from("<I4sIIiiHHII", data, 2)
    if dib == 40 and planes == 1 and bits in (8, 24) and not compression and width > 0 and height > 0:
        pixels = ((width * bits + 31) // 32) * 4 * height
        if len(data) == offset + pixels + 2:
            counted = size == len(data) and hint == pixels + 2
            if counted and bits == 24:
                return Binding("image", "vn_ponscripter:bmp-counted-tail2", {"variant": "bmp-birgb24-counted-tail2-v1"})
            if counted or (bits == 24 and size == len(data) - 2 and hint == pixels % 256):
                return Binding("image", "vn_ponscripter:bmp-advisory-size", {
                    "variant": "bmp-birgb-advisory-size-preserved-v1",
                })
    return Binding("image", "vn_ponscripter:raster", {"format": "bmp"})


def binding(path: str, member: str, data: bytes, names: frozenset[str], *, source_locale=None, result=None) -> Binding | None:
    if not member_candidate(path, member):
        return None
    if member.casefold() == "0.utf":
        return _script(data, source_locale, result)
    if len(data) >= 33 and data.startswith(b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR"):
        width, height = struct.unpack_from(">II", data, 16)
        if width * height > 64_000_000 and data[24:29] == b"\x08\x03\0\0\0":
            return Binding("image", "vn_ponscripter:wide-indexed-png", {"variant": "png-indexed8-wide-native-palette-v1"})
        return Binding("image", "vn_ponscripter:raster", {"format": "png"})
    if len(data) >= 54 and data.startswith(b"BM"):
        return _bitmap(data)
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return Binding("image", "vn_ponscripter:raster", {"format": "webp"})
    return None
