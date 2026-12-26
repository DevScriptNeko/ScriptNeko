"""Static hints for standard XP3 archives and plain KAG scripts.

The host still needs to inspect the index, verify each member's checksum and
exercise the native codecs. In particular, a valid XP3 index can describe
filtered payloads. Never interpret TJS, infer a speaker or select a filter.
"""

import codecs
from hashlib import sha256
import re

from scriptneko.formats.contracts import MAX_DOCUMENT_BYTES
from scriptneko.game_assets.contracts import GameAssetError, MAX_ARCHIVE_MEMBERS

from .model import Binding, Container
from . import kiri_kag, kiri_stock

ENGINE = "KiriKiri"
PLUGIN_IDS = ("vn_kirikiri",)

_XP3 = b"XP3\r\n \n\x1a\x8bg\x01"
_SINGLE = "standard-unprotected-v1"
_CHAIN = "standard-unprotected-chain-v1"
MARKED_PLAIN = "standard-flagged-plain-v1"
TERMINATED = "standard-nul-terminated-v1"
MARKED_TERMINATED = "standard-flagged-plain-nul-v1"
NOTICE_PLAIN = "standard-notice-plain-v1"
MARKED_VARIANTS = (MARKED_PLAIN, MARKED_TERMINATED, NOTICE_PLAIN)
ADDITIONAL_VARIANTS = (*MARKED_VARIANTS, TERMINATED)
WEE3_CODEC = "vn_kirikiri:wee3-legacy-iend-xp3"
WEE3_MUSIC_ARCHIVE = 'wee3-legacy-unprotected-pinned-iend-menu-music-v1'
WEE3_LOCAL_MENU = 'wee3-local-iend-menu-v1'
WEE3_LOCAL_MUSIC = 'wee3-local-iend-menu-music-v1'
WEE3_LOCAL_LAYOUTS = {
    WEE3_LOCAL_MENU: 'ca221a238de64d7332c4da43c9003d6e5e9fb82c869878958560794f640af6fb',
    WEE3_LOCAL_MUSIC: '34de9fb40bb9843f50ded43bb62986a5726f42b4c174923c37c0345861660a3d',
}
WEE3_MUSIC_VARIANTS = (WEE3_MUSIC_ARCHIVE, WEE3_LOCAL_MUSIC)
WEE3_MUSIC = 'main/musiclist.csv'
WEE3_TITLES = 'wee3-utf8-music-titles-v1'
WEE3_INDEX = "3bae5ee46d3c1b53ae886d1536173b53fad16120e80debd0fa590d7fae2a987a"
WEE3_SHA256 = "9587c61069ee4eee67791b9a525237e63aa3848da9ea550bd97e21d447bbb8e8"
_KAG = re.compile(
    r"(?<!\[)\[(?:p|r|l|cm|ct|er|jump|call|link|font|image|locate|wait)(?=[ \t\]])"
    r"|^[ \t]*@(?:p|r|l|cm|ct|er|jump|call|link|font|image|locate|wait)(?=[ \t\r]|$)",
    re.MULTILINE | re.IGNORECASE | re.ASCII,
)
# KAG extensions can mix valid page commands with engine-specific script
# syntax. A successful round trip of those spans does not make them dialogue.
_INFRASTRUCTURE = frozenset({
    "config", "debug", "gsys", "kagplugin", "kagplugins", "macro", "macros", "plugin", "plugins", "system",
})
_LANGUAGE_TOKEN = "fbfpreparelanguage"
_PAIRED_GUARD = '[if exp="kag.FBFPrepareLanguage() == 0"]'
_PAIRED_SPEAKER = re.compile(
    r'\[ps n=[^\s\[\]"\x27&%|\\]{1,128}(?: v=(?:"[a-zA-Z0-9_.-]{1,128}"|[a-zA-Z0-9_.-]{1,128}))?\]'
)
_SIMPLE_TAG = re.compile(r"\[(?:[「」『』rlpc]|cm|clearsg)\]")
_EMBEDDED = re.compile(r"(?:\[|@)(?:iscript|macro|ignore)\b", re.IGNORECASE | re.ASCII)
_KANA = re.compile(r"[ぁ-ゖァ-ヺ]")
_JAPANESE = re.compile(r"[ぁ-ゖァ-ヺ一-龠]")
_LATIN = re.compile(r"[a-zA-Z]{3,}")
_TLG5 = b"TLG5.0\0raw\x1a"
_TLG0 = b"TLG0.0\0sds\x1a"
_ALPHA = b"tags" + (15).to_bytes(4, "little") + b"4:mode=5:alpha,"
_ADDITIVE = b"tags" + (18).to_bytes(4, "little") + b"4:mode=8:addalpha,"


def interested(path: str) -> bool:
    return path.casefold().endswith(".xp3")


def unreadable_patch(paths, archives):
    """Without a patch directory, any base member could be shadowed."""
    indexed = {path.casefold() for path, *_ in archives}
    return any(name not in indexed and
               re.fullmatch(r'patch(?:[0-9]+|[-_][^/]*)?\.xp3', name.rsplit('/', 1)[-1])
               for name in paths)


def legacy_media(path, paths, size, assets, stream, check, *, wee3_music_metadata=False):
    """One validated directory with a retained movie. No generic size override."""
    if path != "data.xp3" or sum(map(interested, paths)) != 1:
        return None
    local = size != 1_805_628_836
    if local and (not 1_805_628_836 + 34 < size <= 2 * 1024**3
                  or any(p.casefold().endswith(('.ks', '.tjs', '.csv')) for p in paths)):
        return None
    check()
    variant = WEE3_MUSIC_ARCHIVE if wee3_music_metadata is True else "wee3-legacy-unprotected-pinned-iend-menu-v1"
    if local:
        # A local export has a relocated, consecutive two-block directory.
        # The codec still verifies the full original and every changed span.
        stream.seek(0)
        header = stream.read(19)
        offset = int.from_bytes(header[11:19], 'little')
        if not header.startswith(_XP3) or not 1_805_628_836 < offset <= size - 34:
            return None
        variant = WEE3_LOCAL_MUSIC if wee3_music_metadata is True else WEE3_LOCAL_MENU
    spec = Container(WEE3_CODEC, {"variant": variant})
    index = assets.inspect(spec.codec_id, stream, spec.config)
    if index.state.size != size or (index.state.signature.hex() != WEE3_INDEX) != local:
        return None
    return spec, index


def options_for_index(path, index, spec, assets, stream, options):
    options = dict(options, legacy=spec.codec_id == WEE3_CODEC)
    if options['legacy'] and spec.config.get('variant') in WEE3_MUSIC_VARIANTS:
        options['wee3_music_metadata'] = True
    # JPEG and BMP qualify only alongside actual scenario candidates.
    # Do not extend reviewed editions, special directories or marked XP3s.
    if (spec.codec_id == 'vn_kirikiri:xp3' and spec.config.get('variant') in (_SINGLE, _CHAIN)
            and not any(options.get(k) for k in ('stock', 'slot', 'kag', 'reopened', 'nm_layout'))
            and any(m.name.casefold().endswith('.ks') for m in index.members)):
        options['ordinary'] = True
    if options.get('slot') and options['slot'].title in ('marco', 'nora'):
        locale = options.pop('psb_locale')
        if options['slot'].stories:
            codec = assets.get_archive_codec(spec.codec_id)
            options['settings'] = codec.locale_context(stream, index, spec.config, locale)
    elif options.get('slot') and options['slot'].locale != 'base':
        codec = assets.get_archive_codec(spec.codec_id)
        options['settings'] = codec.locale_context(stream, index, spec.config)
        options['is_story'] = codec.locale_script
    return options


def directory_variant(codec, stream, error, check, report):
    """Choose one exact layout from metadata. Never repair records or assume a filter."""
    marked = error.code == "protected"

    def fallback(invalid):
        if invalid.location == "xp3_segment_totals":
            notice = None
            if callable(getattr(codec, 'author_directory', None)):
                check()
                try:
                    notice = codec.author_directory(stream)
                except GameAssetError as fault:
                    if fault.code == 'cancelled':
                        raise
            if notice:
                report.xp3_indexes.add(notice['family'])
                if notice['family'] == 'File' and not notice['fields']:
                    return NOTICE_PLAIN
                # Extra index fields have no verified write semantics.
                report.xp3_notes.add('notice')
                report.issues['unsupported'] += 1
                return None
            report.xp3_notes.add("sizes")
        if marked or protected_index(codec, stream, check):
            report.issues["xp3_protected"] += 1
        else:
            report.issues["unsupported"] += 1

    if error.code == "index" or not callable(getattr(codec, "metadata_summary", None)):
        return fallback(error)
    try:
        check()
        summary = codec.metadata_summary(stream)
        check()
    except GameAssetError as invalid:
        if invalid.code == "cancelled":
            raise
        return fallback(invalid)
    count = summary["member_count"]
    terminated = summary["terminal_nul_name_members"]
    marked = marked or bool(summary["protected_members"])
    reason = "xp3_protected" if marked else "unsupported"
    if summary["unsafe_name_reasons"]:
        report.xp3_notes.add("names")
    if (not count or terminated not in (0, count) or summary["unsafe_name_reasons"]
            or summary["unknown_chunks"] or set(summary["info_flags"]) - {"0x00000000", "0x80000000"}):
        report.issues[reason] += 1
        return None
    if terminated:
        return MARKED_TERMINATED if marked else TERMINATED
    if marked and error.code == "protected":
        return MARKED_PLAIN
    report.issues[reason] += 1
    return None


def info_identity(index):
    # Original UTF-16 spelling, length and any terminal NUL are immutable.
    return [(m.state.flags, next(payload[20:] for tag, payload, _ in m.state.chunks if tag == b"info"),
             tuple(body for tag, body, _ in m.state.chunks if tag == b"time"))
            for m in index.members]


def protected_index(codec, stream, check):
    """Diagnose a refused XP3 without accepting records or reading member bodies.

    An invalid first record sometimes precedes protection flags. Use only
    the bundled XP3 reader's bounded block and chunk primitives, including
    its chain limits, cancellation and decompression checks.
    """
    if not all(callable(getattr(codec, k, None)) for k in ("_native_metadata", "_chunks", "_inflate")):
        return False
    remaining = MAX_ARCHIVE_MEMBERS
    try:
        blocks = codec._native_metadata(stream, variant=_CHAIN)[3]
        for _, _, flags, stored, expanded, prefix, encoded in blocks:
            check()
            payload = encoded[prefix:prefix + stored]
            if flags & 1:
                pieces = (payload[i:i + 65536] for i in range(0, stored, 65536))
                payload = b"".join(codec._inflate(pieces, expanded))
            for tag, record, _ in codec._chunks(payload):
                if tag != b"File":
                    continue
                remaining -= 1
                if remaining < 0:
                    return False
                for child, info, _ in codec._chunks(record):
                    if child == b"info" and len(info) >= 22 and info[3] & 0x80:
                        return True
    except GameAssetError:
        check()
    return False


def candidates(path: str, header: bytes, paths: frozenset[str]) -> tuple[Container, ...]:
    if not interested(path) or len(header) < 19 or not header.startswith(_XP3):
        return ()
    offset = int.from_bytes(header[11:19], "little")
    if not 19 <= offset <= 16 * 1024**3 - 9:
        return ()
    if offset >= len(header):
        # A late index is outside the probe window. The standard chain reader
        # also validates a single block and does not relax protection checks.
        variant = _CHAIN
    elif header[offset] in (0, 1):
        variant = _SINGLE
    elif header[offset] in (0x80, 0x81):
        variant = _CHAIN
    else:
        return ()
    return (Container("vn_kirikiri:xp3", {"variant": variant}),)


def _morgana_ui(slot, path, member):
    if not slot or slot.title not in ('morgana', 'requiem') or path != slot.path:
        return False
    if slot.locale.endswith('-window'):
        return member in ('system/Override.tjs', 'system/MainWindow.tjs')
    return slot.locale.endswith('-ui') and member == 'system/Override.tjs'


def _hashihime_ui(slot, path, member):
    if not slot or slot.title != 'hashihime' or path != slot.path:
        return False
    labels = slot.locale in ('en-labels', 'zh-CN-labels', 'zh-TW-labels',
                             'en-names', 'zh-CN-names', 'zh-TW-names')
    if member in ('system/Menus.tjs', 'system/Override.tjs'):
        return labels
    return ((labels or slot.locale in ('en-ui', 'zh-CN-ui', 'zh-TW-ui'))
            and member in ('system/Terms.tjs', 'system/TermsDialog.tjs',
                           'system/MainWindow.tjs', 'system/YesNoDialog.tjs'))


_NORA_LABELS = {
    '2aaa74e086b0602416ab87b9cbb8939e0dc04d433f33916b1d9a0eb850eba141': ('en', 'zh-CN', 'zh-TW'),
    '2b85ebade5ad482514b76f7d343309f93691cc668ec06e342effd777b2dfa3d1': ('ja', 'en', 'zh-CN', 'zh-TW'),
    '34f1beb96a7f8d4c298f56a196e586103baa0d57d1095a3dc233e068e130640b': ('en', 'zh-CN', 'zh-TW'),
    '3cd992ccf3ad78815e4bc0d8e8f0eb52ce3b30d4e421eeaa5b25a1cb8e8c56d8': ('en', 'zh-CN', 'zh-TW'),
    '5cdfa159e277933f4a3cd7a18fc08ded4b14494f72774e021fcd5f81777afc2f': ('ja', 'en', 'zh-CN', 'zh-TW'),
    '6c2e5f1abab90edd98e4246e7e355ff2725c3fa5ba2c12e50ee94a7fdd6151b6': ('en', 'zh-CN', 'zh-TW'),
    '731df6d1b51377f3741a503faa658994ac816fb791a4fccc587447a462b9d1da': ('en', 'zh-CN', 'zh-TW'),
    '7324ed053fb6f678037f95cd393b0a893f62f646de6e6f266b537e00c85c0928': ('ja', 'en', 'zh-CN', 'zh-TW'),
    '7f79963a71322d1268dd3f0589ee62e9675248ac1d837e46da00f251c4a28ad6': ('en',),
    '85c3d586bd3501d62af3ba1533362060efbc02b41560783afc82c20c42255eef': ('ja', 'en', 'zh-CN', 'zh-TW'),
    '946a381d63af73f0862b1401feaeba06ef15a0f6890afecf5b0e06d5fe53a8a4': ('ja', 'en', 'zh-CN', 'zh-TW'),
    'a8ca3e49176874aaa7a29b4791f6588f270b5c4dffa6531cff3b80cfd2d87084': ('ja', 'en', 'zh-CN', 'zh-TW'),
    'b8e6b9f2c10436b75a2cd78e882d66a59259f6997663f6a3710df3ab7ef6fc72': ('en',),
    'd7269e56c9c663526362ca82a273aa50917971e513275bb2715d25ea1a1c5ccd': ('en', 'zh-CN', 'zh-TW'),
    'dd7de5fff4cbfb5381a27594cb409e0c62294902fa2f202254cb1dc9be78d650': ('ja', 'en', 'zh-CN', 'zh-TW'),
    'ec019f6ce5cb4e511356631cbf8578a8d0eea5d7663a65a60d2310bb6addaf78': ('en', 'zh-CN', 'zh-TW'),
    'ecfd1f2df73bd72fb36e5f2b1b1d6a42608908747375114eec627dd5f1ec3967': ('ja', 'en', 'zh-CN', 'zh-TW'),
}


def _marco_ui_revision(slot):
    return (slot.title == 'marco' and slot.path == 'data.xp3' and slot.locale == 'data-ui-local'
            and getattr(slot, 'revision_of', '') == '069a254bb0820863760103c6c128b8ef5b5cb4694cd39774014bddc55c79b1d9'
            and slot.digest != slot.revision_of)


def _nora_revision(slot):
    return (slot.title == 'nora' and slot.path == 'data.xp3'
            and slot.locale in ('data-ui-local-ja', 'data-ui-local-en', 'data-ui-local-zh-CN', 'data-ui-local-zh-TW')
            and getattr(slot, 'revision_of', '') == '15a58e7da011206f584155f418831ec7b87af55c95b602e9b591034b19a6cd61'
            and slot.digest != slot.revision_of)


def member_candidate(path: str, member: str, *, legacy=False, nm_layout=False, stock=None,
                     slot=None, settings=None, is_story=None, jpeg=None, kag=None, reopened=None,
                     ordinary=False, kag_unicode=False, wee3_music_metadata=False) -> bool:
    if legacy and wee3_music_metadata is True and path == 'data.xp3' and member == WEE3_MUSIC:
        return True
    if reopened is not None:
        return member in reopened
    if kag:
        return path == kag.path and kiri_kag.candidate(kag, member)
    if stock and kiri_stock.candidate(stock, path, member):
        return True
    if slot and slot.title in ('marco', 'nora') and member.endswith('.scn'):
        return bool(slot.stories) and path == slot.path
    if slot and slot.title in ('marco', 'nora') and member.endswith('.pimg'):
        return True
    if (slot and member.endswith('.cur') and slot.title in ('marco', 'nora')
            and path == slot.path == 'data.xp3'
            and (slot.locale == 'data-ui' or _nora_revision(slot) or _marco_ui_revision(slot))):
        return True
    if _hashihime_ui(slot, path, member) or _morgana_ui(slot, path, member):
        return True
    if ordinary and interested(path) and member.casefold().endswith(('.jpg', '.jpeg', '.bmp')):
        return True
    if interested(path) and member.casefold().endswith(('.jpg', '.jpeg')):
        return bool(slot or stock)
    return interested(path) and (member.casefold().endswith((".ks", ".png", ".tlg"))
                                 or legacy and member in ("main/tipsdata.tjs", "main/Override.tjs"))


def _paired_japanese(text: str) -> bool:
    """Prove the alternate branch's direction without interpreting expressions.

    The native paired-display reader recognizes short, matching branches.
    Require independent, typed speaker turns for this exact dialect and
    decline English-only literals in the proposed Japanese side.
    """
    if len(text) > 2 * 1024**2 or text.count("\n") + text.count("\r") > 200_000 or _EMBEDDED.search(text):
        return False
    lines = [line.strip() for line in text.splitlines()]
    witnesses = 0
    for i, line in enumerate(lines):
        if line.startswith(";") or _LANGUAGE_TOKEN not in line.casefold():
            continue
        if line != _PAIRED_GUARD:
            return False
        # Up to four lines per side, matching the native parser's bound.
        end = min(i + 11, len(lines))
        try:
            middle = lines.index("[else]", i + 1, end)
            close = lines.index("[endif]", middle + 1, end)
        except ValueError:
            continue
        if not (2 <= middle - i <= 5 and 2 <= close - middle <= 5):
            continue
        for alternate in lines[middle + 1:close]:
            if alternate.startswith(("@", ";", "*")):
                continue
            literal = re.sub(r"\[[^\[\]]*\]", "", alternate)
            if not _JAPANESE.search(literal) and (_LATIN.search(literal) or (
                    re.search("[a-zA-Z]", literal) and any(_KANA.search(s) for s in lines[i + 1:middle]))):
                return False
        if not i or middle != i + 2 or close != middle + 2 or not _PAIRED_SPEAKER.fullmatch(lines[i - 1]):
            continue
        left, right = (_SIMPLE_TAG.sub("", lines[j]) for j in (i + 1, middle + 1))
        if any("[" in s or "]" in s or s.lstrip().startswith(("@", ";", "*")) for s in (left, right)):
            continue
        if _LATIN.search(left) and not _JAPANESE.search(left) and _KANA.search(right):
            witnesses += 1
    return witnesses >= 2


def _scenario(data: bytes, *, nm_layout=False, ordinary=False, kag_unicode=False) -> Binding | None:
    if len(data) > MAX_DOCUMENT_BYTES or data.startswith((codecs.BOM_UTF32_LE, codecs.BOM_UTF32_BE)):
        return None
    for bom, encoding in (
        (codecs.BOM_UTF8, "utf-8-sig"),
        (codecs.BOM_UTF16_LE, "utf-16-le"),
        (codecs.BOM_UTF16_BE, "utf-16-be"),
    ):
        if data.startswith(bom):
            choices = (encoding,)
            break
    else:
        # An ASCII-only source reveals nothing about non-ASCII edits.
        if data.isascii():
            return None
        choices = ("utf-8", "cp932")

    match, text = None, ""
    for encoding in choices:
        try:
            decoded = data.decode(encoding, errors="strict")
        except UnicodeDecodeError:
            continue
        if match is not None:
            return None  # Two valid decodings can produce different dialogue.
        match, text = encoding, decoded
    if match is None:
        return None
    if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]", text):
        return None
    if match == "cp932":
        # A stray high byte in an otherwise Western script can also decode
        # under cp932. Require Japanese text and a lossless byte round trip.
        if not re.search(r"[\u3041-\u3096\u30a1-\u30fa\u4e00-\u9fff]", text):
            return None
        if re.search(r"[\ue000-\uf8ff]", text) or data != text.encode("cp932"):
            return None
    text = text.removeprefix("\ufeff")
    if _LANGUAGE_TOKEN in text.casefold():
        if match == "utf-16-le" and _paired_japanese(text):
            return Binding("dialogue", "vn_kirikiri:seven-days-ja-paired-display",
                           {"variant": "seven-days-ja-paired-display-v1"})
        return None  # The generic reader would mix both language branches.
    if nm_layout and '[nm t=' in text and re.search(r'\[(?:np|wvl|wveh|l)\]', text):
        return Binding("dialogue", "vn_kirikiri:kag", {"variant": "kag-nm-literal-v1", "encoding": match})
    if re.search(r'(?<!\[)\[\s*wrap\b', text, re.ASCII | re.IGNORECASE):
        # Paired display words must be updated together. A failed parse must
        # never fall through to a writer which changes only the visible copy.
        if (not ordinary or match not in ('cp932', 'utf-16-le')
                or '[wrap text="' not in text or not _KAG.search(text)):
            return None
        if kag_unicode is True and match == 'cp932':
            return Binding('dialogue', 'vn_kirikiri:kag', {'variant': 'kag-unicode-auto-v1', 'dialect': 'wrap'})
        return Binding('dialogue', 'vn_kirikiri:kag', {'variant': 'insani-wrap-v1', 'encoding': match})
    if _KAG.search(text):
        # Reopening a converted file must keep KAG line-control spans out
        # of dialogue just as it did in CP932. Never promote a wide input.
        line_control = match == 'utf-16-le' and re.search(r'(?:^|[\r\n\]])\\(?=\[|[\r\n]|$)', text)
        if ordinary and (line_control or (kag_unicode is True and match == 'cp932')):
            return Binding('dialogue', 'vn_kirikiri:kag', {'variant': 'kag-unicode-auto-v1', 'dialect': 'plain'})
        return Binding("dialogue", "vn_kirikiri:kag", {"variant": "kag-text-v1", "encoding": match})
    return None


def _tlg(data: bytes) -> Binding | None:
    # TLG0 is a wrapper. Never infer compositing mode from channel count alone.
    offset = 0
    if data.startswith(_TLG0):
        offset = len(_TLG0) + 4
        end = offset + int.from_bytes(data[len(_TLG0):offset], "little")
        if end < offset + len(_TLG5) + 1:
            return None
        if end + len(_ADDITIVE) == len(data) and data.endswith(_ADDITIVE):
            if data.startswith(_TLG5 + b"\x03", offset):
                return Binding("image", "vn_kirikiri:tlg5-opaque-additive",
                               {"variant": "tlg5-sds-rgb-addalpha-opaque-v1"})
            return None
        if end + len(_ALPHA) != len(data) or not data.endswith(_ALPHA):
            return None
    if data.startswith(_TLG5 + b"\x04", offset):
        return Binding("image", "vn_kirikiri:tlg5-rgba", {"variant": "tlg5-four-channel-straight-alpha-v1"})
    return None


def binding(path: str, member: str, data: bytes, names: frozenset[str], *,
            legacy=False, nm_layout=False, stock=None, slot=None, settings=None, is_story=None,
            jpeg=None, kag=None, reopened=None, ordinary=False, kag_unicode=False,
            wee3_music_metadata=False) -> Binding | None:
    if reopened is not None:
        return reopened.get(member)
    if kag:
        return kiri_kag.binding(kag, member, data) if path == kag.path else None
    if stock and kiri_stock.candidate(stock, path, member):
        return kiri_stock.binding(stock, path, member, data, include_saves=True, include_chrono=True)
    if slot and slot.title in ('marco', 'nora') and slot.stories and path == slot.path and member.endswith('.scn'):
        if (slot.title == 'nora' and path == 'data.xp3'
                and settings == {'variant': 'nora-plain-v1', 'locale': 'ja'}
                and sha256(member.encode()).hexdigest() == '8d6f519793ed254fc7819cfdffa1ee3813bf7db7cc79901933ef73ca038ca383'
                and ((slot.locale == 'data-ui'
                      and slot.digest == '15a58e7da011206f584155f418831ec7b87af55c95b602e9b591034b19a6cd61'
                      and sha256(data).hexdigest() == 'a88c3cc02aa7e1fb1121cd6ad6655518c6d7689baf1abce1b0f5a4868f8ddca6')
                     or (slot.locale == 'data-ui-local-ja' and _nora_revision(slot)))):
            return Binding('dialogue', 'vn_kirikiri:kag', {'variant': 'nora-matched-ja-v1', 'locale': 'ja'})
        if (slot.title == 'nora' and path == 'data.xp3' and settings
                and ((slot.locale == 'data-ui'
                      and slot.digest == '15a58e7da011206f584155f418831ec7b87af55c95b602e9b591034b19a6cd61')
                     or (_nora_revision(slot) and slot.locale == 'data-ui-local-' + settings.get('locale', '')))
                and settings.get('locale') in _NORA_LABELS.get(sha256(member.encode()).hexdigest(), ())
                and settings == {'variant': 'nora-plain-v1', 'locale': settings['locale']}):
            return Binding('dialogue', 'vn_kirikiri:kag', {'variant': 'nora-labels-v1', 'locale': settings['locale']})
        if (slot.title == 'marco' and path == 'patch.xp3'
                and settings == {'variant': 'marco-plain-v1', 'locale': 'ja'}
                and (sha256(data).hexdigest() == 'ec7507399a28b0fa5c31b25c93d9b38e404b1b78fe2d7cfbf16dafa58a1817db'
                     or (getattr(slot, 'locale', '') == 'patch-local-ja' and sha256(member.encode()).hexdigest()
                         == '3cf50ece573b5d81b8c2ed06afb5c63b1aa4a1877de8f19e291ec42447bb89e4'))):
            return Binding('dialogue', 'vn_kirikiri:kag', {'variant': 'marco-ruby-v1', 'locale': 'ja'})
        return Binding('dialogue', 'vn_kirikiri:kag', settings)
    if slot and slot.title in ('marco', 'nora') and member.endswith('.pimg'):
        return Binding('image', 'vn_kirikiri:seven-days-psd-layer-rgba', {'variant': 'marco-pimg-tlg5-v1'})
    if (slot and member.endswith('.cur') and slot.title in ('marco', 'nora')
            and path == slot.path == 'data.xp3'
            and (slot.locale == 'data-ui' or _nora_revision(slot) or _marco_ui_revision(slot))):
        return Binding('image', 'vn_kirikiri:seven-days-psd-layer-rgba', {'variant': f'{slot.title}-ui-cursor-v1'})
    if slot and (member.casefold().endswith('.ks') or _hashihime_ui(slot, path, member)
                 or _morgana_ui(slot, path, member)):
        if (slot.title == 'hashihime' and member == 'scenario/save.ks'
                and not slot.locale.endswith(('-ui', '-labels', '-names'))):
            return None
        if settings and is_story(member, data, settings):
            if slot.title in ('morgana', 'requiem') and member == 'scenario/macro.ks':
                if (not slot.locale.endswith('-window') or settings.get('dialect') not in
                        ('morgana-zh-bookmarks-v1', 'morgana-bookmarks-v1')):
                    return None
                settings = dict(settings, dialect='morgana-names-v1')
            if slot.title == 'hashihime' and slot.locale.endswith('-names'):
                settings = dict(settings)
                entries = settings.pop('nameplates')
                if member.casefold().endswith('.ks') and member != 'scenario/save.ks':
                    if member not in entries:
                        return None
                    settings = entries[member]
            return Binding('dialogue', 'vn_kirikiri:kag', settings)
        return None
    if jpeg and (slot or stock) and member.casefold().endswith(('.jpg', '.jpeg')):
        if slot and path == slot.path and _marco_ui_revision(slot):
            # An edited tile sheet or metadata-heavy thumbnail loses its
            # stock file hash. Their reviewed names and positions do not move.
            digest = sha256(member.encode()).hexdigest()
            variant = {
                '5739a3b5a74f915f95c97f2c57b117fe8a010fc3328c81b0a6e35627b48bcc9b': 'nora-atlas-local-v1',
                '934df32263b621dda9d434ecb3b5966a00a41fae74ff07a2b6aca66c730130d6': 'marco-ui-thumb-v1',
            }.get(digest, 'marco-metadata-v1')
            return Binding('image', 'vn_kirikiri:seven-days-jpeg-metadata', {'format': 'jpeg', 'variant': variant})
        if slot and slot.title == 'marco' and slot.locale == 'data-ui' and path == slot.path:
            return Binding('image', 'vn_kirikiri:seven-days-jpeg-metadata', jpeg.marco_ui_config(data))
        if slot and _nora_revision(slot) and path == slot.path:
            return Binding('image', 'vn_kirikiri:seven-days-jpeg-metadata',
                           {'format': 'jpeg', 'variant': 'nora-atlas-local-v1'})
        if slot and slot.title == 'nora' and slot.locale in ('data', 'data-ui') and path == slot.path:
            return Binding('image', 'vn_kirikiri:seven-days-jpeg-metadata', jpeg.nora_atlas_config(data))
        if slot and slot.title in ('marco', 'nora'):
            return Binding('image', 'vn_kirikiri:seven-days-jpeg-metadata',
                           {'format': 'jpeg', 'variant': 'marco-metadata-v1'})
        if slot and slot.locale == 'base':
            return Binding('image', 'vn_kirikiri:jpeg', {'format': 'jpeg'})
        return Binding('image', 'vn_kirikiri:seven-days-jpeg-metadata', jpeg.stock_config(data))
    if ordinary and interested(path):
        if member.casefold().endswith(('.jpg', '.jpeg')) and data.startswith(b'\xff\xd8\xff'):
            return Binding('image', 'vn_kirikiri:seven-days-jpeg-metadata',
                           {'format': 'jpeg', 'variant': 'kag-native-jpeg-v1'})
        if member.casefold().endswith('.bmp') and data.startswith(b'BM'):
            return Binding('image', 'vn_kirikiri:png', {'format': 'bmp'})
    if not member_candidate(path, member, legacy=legacy, wee3_music_metadata=wee3_music_metadata):
        return None
    if legacy:
        if member == WEE3_MUSIC:
            return Binding("dialogue", "vn_kirikiri:wee3-legacy-tips", {"variant": WEE3_TITLES})
        if member.endswith(".ks"):
            return Binding("dialogue", "vn_kirikiri:wee3-legacy-authored-names",
                           {"variant": "wee3-kag-visible-names-v2", "encoding": "utf-16-le"})
        if member == "main/tipsdata.tjs":
            return Binding("dialogue", "vn_kirikiri:wee3-legacy-tips", {"variant": "wee3-tjs-tips-literals-v1"})
        if member == "main/Override.tjs":
            return Binding("dialogue", "vn_kirikiri:wee3-legacy-tips", {"variant": "wee3-tjs-menu-en-v1"})
        if member == "evimage/evcg51_02.png":
            return Binding("image", "vn_kirikiri:wee3-exact-iend-png", {"variant": "wee3-exact-iend-trailer-v1"})
    name = member.casefold()
    if name.endswith(".ks"):
        parts = name.replace("\\", "/").split("/")
        if _INFRASTRUCTURE.intersection(parts[:-1]) or parts[-1][:-3] in _INFRASTRUCTURE:
            return None
        return _scenario(data, nm_layout=nm_layout, ordinary=ordinary, kag_unicode=kag_unicode)
    elif name.endswith(".png") and data.startswith(b"\x89PNG\r\n\x1a\n"):
        return Binding("image", "vn_kirikiri:png", {"format": "png"})
    elif name.endswith(".tlg"):
        if (slot and slot.title == 'marco' and slot.path == path == 'fgimage.xp3'
                and data.startswith(_TLG5 + b'\x04') and len(data) >= 28
                and int.from_bytes(data[20:24], 'little') == 4):
            w, h = int.from_bytes(data[12:16], 'little'), int.from_bytes(data[16:20], 'little')
            if w <= 5000 and h <= 4096 and 4 * 1024**2 < w * h <= 20_000_000:
                return Binding('image', 'vn_kirikiri:tlg5-rgba', {'variant': 'marco-foreground-tlg5-v1'})
        if (slot and slot.title == 'nora' and slot.path == path == 'fgimage.xp3'
                and data.startswith(b'TLG6.0\0raw\x1a\x04\0\0\0', 15 if data.startswith(_TLG0) else 0)):
            return Binding('image', 'vn_kirikiri:tlg5-rgba', {'variant': 'nora-tlg6-local-rgba-v1'})
        return _tlg(data)
    return None
