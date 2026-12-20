# SPDX-License-Identifier: GPL-3.0-only
"""Contextual native translations in eight installed OneShot desktop slots."""

from dataclasses import dataclass
from hashlib import sha256
from contextlib import nullcontext

from scriptneko.sdk import (
    ArchiveIndex,
    ArchiveMember,
    Document,
    GameAssetError,
    Unit,
    native_context_to_dict,
)
from . import complete_text as text
from .locale_po_syntax import parse_po
from .complete_package import META, PINNED, CompleteEnglishSlot
from .pair import EnglishSlot, mapping
from .speaker_names import physical_portrait, verified_name


ID = "vn_oneshot_po:existing-localized-po"
CONFIG = {"variant": "oneshot-existing-desktop-localized-po-v1"}
SLOTS = {
    "es": "Languages/es.po",
    "fr": "Languages/fr.po",
    "it": "Languages/it.po",
    "ja": "Languages/ja.po",
    "ko": "Languages/ko.po",
    "pt-BR": "Languages/pt_BR.po",
    "ru": "Languages/ru.po",
    "zh-Hans": "Languages/zh_CN.po",
}
WITNESSES = dict(
    PINNED,
    **{
        "Languages/language_fonts.ini": "c3ac245509243efcb19f8c0bc2e26a37e469093ac079c9fca5ed21bf82bbb9fd"
    },
)
HEAD = b"SN-ONESHOT-EXISTING-PO\0"
JA_UNADMITTED_PORTRAIT = (
    "f498c8b610e31689f4452bcadfa42aae59928c57db3488a20986266d368f6c6b"
)


@dataclass(frozen=True)
class Segment:
    key: str
    left: str
    original: str
    right: str
    token: str


def admitted(raw, locale):
    for crc, row in parse_po(raw, locale).items():
        if (
            row.source in META
            or not (row.referenced or row.source.startswith("@ed "))
            or not row.target
        ):
            continue
        prefix, body, suffix = text.split_text(row.target)
        en_prefix, en_body, en_suffix = text.split_text(row.source)
        original = text.parts(en_body)
        try:
            translated = text.parts(body)
        except text.FormatError:
            if (
                locale == "ja"
                and sha256(row.target.encode("utf8")).hexdigest()
                == JA_UNADMITTED_PORTRAIT
            ):
                continue
            raise
        if (
            prefix != en_prefix
            or suffix != en_suffix
            or tuple(x[1] for x in original) != tuple(x[1] for x in translated)
        ):
            continue
        ident = f"{crc:08x}"
        portraits = [prefix[1:].split(" ", 1)[0] if prefix.startswith("@") else None]
        portraits.extend(token.lstrip("\\")[1:] for _, token in translated[:-1])
        yield row, ident, prefix, suffix, original, translated, portraits


def unpack(raw):
    if type(raw) is not bytes or not raw.startswith(HEAD):
        text.fail("variant", "Expected a scoped OneShot native locale projection")
    end = raw.find(b"\0", len(HEAD))
    if end == -1 or raw[len(HEAD) : end] not in tuple(l.encode("ascii") for l in SLOTS):
        text.fail("locale", "Unknown original OneShot localized PO slot")
    return raw[: end + 1], raw[end + 1 :], raw[len(HEAD) : end].decode("ascii")


class LocalizedPo:
    api_version, version, format_id = 1, "1.0.0", ID

    @staticmethod
    def validate_config(config):
        if mapping(config, 1) != CONFIG:
            text.fail("config", "Expected the native OneShot locale projection")

    def parse(self, raw, config):
        self.validate_config(config)
        _, native, locale = unpack(raw)
        units, rows = [], []
        # The selected files carry the same English keys, which bind the verified portrait names.
        for row, ident, prefix, suffix, original, translated, portraits in admitted(
            native, locale
        ):
            segments = []
            for i, ((body, tok), (eng, _), portrait) in enumerate(
                zip(translated, original, portraits, strict=True)
            ):
                left, source, right = text.segment_core(body, i)
                key = f"{ident}:{i}"
                edit = text.editable(source)
                segments.append(Segment(key if edit else "", left, source, right, tok))
                if edit:
                    _, eng_body, _ = text.segment_core(eng, i)
                    linked = physical_portrait(
                        Unit(
                            key,
                            eng_body,
                            speaker=portrait
                            if portrait not in ("ed", "desktop", "credits")
                            else None,
                        )
                    )
                    units.append(
                        Unit(
                            key, source, order=len(units), speaker=verified_name(linked)
                        )
                    )
            if any(s.key for s in segments):
                rows.append((row.target_span, prefix, suffix, tuple(segments)))
        return Document(ID, raw, tuple(units), tuple(rows))

    def render(self, doc, translations, config):
        header, body, _ = unpack(doc.raw)
        clean = self.parse(doc.raw, config)
        if not text.same(clean, doc):
            text.fail("snapshot", "OneShot native localized document changed")
        edits = mapping(translations, len(clean.units))
        if set(edits) - {u.key for u in clean.units}:
            text.fail("mapping", "Unknown OneShot localized row")
        changes = []
        for (begin, end), prefix, suffix, segments in clean.state:
            if all(edits.get(s.key, s.original) == s.original for s in segments):
                continue
            values = []
            for segment in segments:
                target = edits.get(segment.key, segment.original)
                if target != segment.original:
                    text.target(segment.original, target)
                    if not target.strip():
                        text.fail(
                            "control",
                            "OneShot localized text cannot be replaced by an empty value",
                        )
                values.append(segment.left + target + segment.right + segment.token)
            changes.append((begin, end, text.quote(prefix + "".join(values) + suffix)))
        if not changes:
            return doc.raw
        out = []
        at = 0
        for begin, end, value in changes:
            out.extend((body[at:begin], value))
            at = end
        result = header + b"".join((*out, body[at:]))
        fresh = self.parse(result, config)
        if [(u.key, u.source, u.speaker) for u in fresh.units] != [
            (u.key, edits.get(u.key, u.source), u.speaker) for u in clean.units
        ]:
            text.fail(
                "identity",
                "OneShot localized text edits affected separate commands or units",
            )
        return result


@dataclass(frozen=True)
class Snapshot:
    locale: tuple
    hashes: tuple
    selected: str
    view_sha: bytes


class LocalizedPoSlots:
    api_version, version, codec_id, can_write = 2, "1.0.0", ID, True
    batch_read_api_version = 1

    def __init__(self, cancellation=None):
        self.io = EnglishSlot(cancellation)
        self.fmt = LocalizedPo()

    def validate_config(self, config):
        self.fmt.validate_config(config)

    def validate_context(self, config, *, context):
        self.validate_config(config)
        locales = native_context_to_dict(context)
        if locales["source_locale"] not in SLOTS:
            raise GameAssetError(
                "locale", "Choose a verified installed OneShot source locale"
            )

    def open(self, sources, config, context):
        self.validate_context(config, context=context)
        if set(sources) != set(SLOTS.values()) | set(WITNESSES):
            raise GameAssetError(
                "sources",
                "Expected exact OneShot desktop locale sources and loader witnesses",
            )
        CompleteEnglishSlot.distinct(sources.values())
        raw = {n: self.io.read(s) for n, s in sources.items()}
        for name, expected in WITNESSES.items():
            if sha256(raw[name]).hexdigest() != expected:
                raise GameAssetError(
                    "edition", "OneShot desktop locale loader witness differs"
                )
        selected = SLOTS[context.source_locale]
        view = HEAD + context.source_locale.encode() + b"\0" + raw[selected]
        state = Snapshot(
            (context.source_locale, context.target_locale),
            tuple((n, sha256(raw[n]).digest()) for n in sorted(raw)),
            selected,
            sha256(view).digest(),
        )
        return (
            ArchiveIndex(
                ID, (ArchiveMember("view", "localized.po.view", len(view)),), state
            ),
            raw,
            view,
        )

    def inspect(self, sources, config, *, context):
        return self.open(sources, config, context)[0]

    def read_member(self, sources, index, key, output, config, *, context):
        return self.read_members(
            sources,
            index,
            (key,),
            lambda _: nullcontext(output),
            config,
            context=context,
        )

    def read_members(self, sources, index, keys, opened, config, *, context):
        current, _, view = self.open(sources, config, context)
        if not text.same(current, index) or keys not in (("view",), ["view"]):
            raise GameAssetError("snapshot", "Invalid OneShot native view")
        with opened("view") as dest:
            self.io.write(dest, view)
        if not text.same(self.inspect(sources, config, context=context), current):
            raise GameAssetError("conflict", "OneShot slots changed while reading")

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        current, raw, view = self.open(sources, config, context)
        outputs = mapping(outputs, len(raw))
        replacements = mapping(replacements, 1)
        if (
            not text.same(current, index)
            or set(outputs) != set(raw)
            or set(replacements) - {"view"}
        ):
            raise GameAssetError("snapshot", "Invalid OneShot localized slot outputs")
        CompleteEnglishSlot.distinct(
            [*sources.values(), *outputs.values(), *replacements.values()]
        )
        for output in outputs.values():
            self.io.empty(output)
        if "view" in replacements:
            updated = self.io.read(replacements["view"], text.MAX_VIEW)
            head, native, _ = unpack(updated)
            if not view.startswith(head):
                raise GameAssetError(
                    "locale", "OneShot native locale projection changed"
                )
            before = self.fmt.parse(view, config)
            after = self.fmt.parse(updated, config)
            if [unit.key for unit in before.units] != [
                unit.key for unit in after.units
            ]:
                raise GameAssetError(
                    "metadata", "OneShot localized unit identity changed"
                )
            edits = {
                new.key: new.source
                for old, new in zip(before.units, after.units, strict=True)
                if old.source != new.source
            }
            if self.fmt.render(before, edits, config) != updated:
                raise GameAssetError(
                    "metadata",
                    "OneShot localized rewrite altered protected native structure",
                )
            raw[current.state.selected] = native
        if not text.same(self.inspect(sources, config, context=context), current):
            raise GameAssetError("conflict", "OneShot slots changed before export")
        for name, output in outputs.items():
            self.io.write(output, raw[name])
