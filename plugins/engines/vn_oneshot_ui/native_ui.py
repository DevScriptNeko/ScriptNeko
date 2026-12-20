# SPDX-License-Identifier: GPL-3.0-only
"""One native archive view over installed settings labels and external puzzle notes."""

from collections.abc import Mapping
from contextlib import nullcontext
from dataclasses import dataclass
from hashlib import sha256
from io import UnsupportedOperation
from os import fstat

from scriptneko.sdk import (
    ArchiveIndex,
    ArchiveMember,
    FormatError,
    GameAssetError,
    native_context_to_dict,
)
from .internal_labels import InternalDesktopLabels, CONFIG as LABEL_CONFIG
from .printable_note import PrintableNoteTemplate, CONFIG as NOTE_CONFIG

ID = "vn_oneshot_ui:desktop-locale-resources"
CONFIG = {"variant": "oneshot-native-desktop-ui-and-notes-v1"}
LOCALES = {
    "en": "",
    "es": "es",
    "fr": "fr",
    "it": "it",
    "ja": "ja",
    "ko": "ko",
    "pt-BR": "pt_BR",
    "ru": "ru",
    "zh-Hans": "zh_CN",
}
WITNESSES = {
    "oneshot.exe": "20fb75156666d3c8df91d949c271d080367abbb7b20f9687c47985b70a9bb616",
    "Data/xScripts.rxdata": "1e3e3badb643f81f72c5e8ca3484ea773121653b1e616d12c9570afd3fbdfd58",
    "Languages/internal/language_fonts.ini": "0dd05637664160c0e90ea7a767b5f958d4040f8aa7f561561682e3ba38ef6be2",
    "Languages/internal/language_sizes.ini": "f9275d6a37f73bd45d16e3426b0ad16ee6cf5b125562c5a9829576b9452481b9",
}
MAX_BYTES = 64 * 1024


def locale_paths(code):
    lang = LOCALES[code]
    labels = (
        [("settings", f"Languages/internal/{lang}.po", "settings.po")] if lang else []
    )
    notes = f"Languages/safetext/{lang + '/' if lang else ''}"
    return (
        *labels,
        ("safe1", notes + "safe1.txt", "safe1.txt"),
        ("safe2", notes + "safe2.txt", "safe2.txt"),
    )


FILES = frozenset(path for code in LOCALES for _, path, _ in locale_paths(code))
READERS = {
    "settings": (InternalDesktopLabels(), LABEL_CONFIG),
    "safe1": (PrintableNoteTemplate(), NOTE_CONFIG),
    "safe2": (PrintableNoteTemplate(), NOTE_CONFIG),
}


def exact_mapping(value, maximum):
    if not isinstance(value, Mapping) or len(value) > maximum:
        raise GameAssetError(
            "mapping", "Expected a bounded OneShot desktop package mapping"
        )
    copied = dict(value.items())
    if len(copied) != len(value) or any(type(key) is not str for key in copied):
        raise GameAssetError("mapping", "Invalid OneShot desktop package mapping")
    return copied


def distinct(streams):
    objects = set()
    files = set()
    for stream in streams:
        if id(stream) in objects:
            raise GameAssetError(
                "stream", "OneShot desktop package streams must be distinct"
            )
        objects.add(id(stream))
        try:
            info = fstat(stream.fileno())
        except AttributeError, UnsupportedOperation:
            continue
        key = (info.st_dev, info.st_ino)
        if info.st_ino and key in files:
            raise GameAssetError(
                "stream", "OneShot desktop package streams alias a physical file"
            )
        files.add(key)


def read(stream, maximum=MAX_BYTES):
    try:
        old = stream.tell()
        stream.seek(0)
        raw = stream.read(maximum + 1)
        stream.seek(old)
        if type(raw) is not bytes or not 0 < len(raw) <= maximum:
            raise ValueError("Unbounded stream")
        return raw
    except (AttributeError, OSError, TypeError, ValueError) as error:
        raise GameAssetError(
            "stream", "Invalid OneShot desktop package stream"
        ) from error


@dataclass(frozen=True)
class Snapshot:
    locale_pair: tuple[str, str]
    hashes: tuple


class NativeDesktopResources:
    api_version, codec_id, version, can_write = 2, ID, "1.0.0", True
    batch_read_api_version = 1

    @staticmethod
    def validate_config(config):
        captured = exact_mapping(config, 2)
        names = captured.get("witnesses")
        if (
            captured.get("variant") != CONFIG["variant"]
            or not isinstance(names, (list, tuple))
            or tuple(names) not in (tuple(WITNESSES), tuple(WITNESSES)[2:])
        ):
            raise GameAssetError(
                "config", "Expected a native OneShot desktop resources package"
            )

    def validate_context(self, config, *, context):
        self.validate_config(config)
        if native_context_to_dict(context)["source_locale"] not in LOCALES:
            raise GameAssetError(
                "locale", "Choose an installed OneShot desktop language"
            )

    def _open(self, sources, config, context):
        self.validate_context(config, context=context)
        streams = exact_mapping(sources, len(FILES) + len(WITNESSES))
        witnesses = tuple(config["witnesses"])
        if set(streams) != FILES | set(witnesses):
            raise GameAssetError(
                "sources",
                "Expected the exact installed OneShot desktop resource inventory",
            )
        distinct(streams.values())
        sources = {
            name: read(stream, 8 * 1024**2 - 1 if name in witnesses else MAX_BYTES)
            for name, stream in streams.items()
        }
        if any(
            sha256(sources[name]).hexdigest() != WITNESSES[name] for name in witnesses
        ):
            raise GameAssetError("edition", "OneShot desktop UI loader witness differs")
        selection = locale_paths(context.source_locale)
        state = Snapshot(
            (context.source_locale, context.target_locale),
            tuple(
                (name, sha256(raw).digest()) for name, raw in sorted(sources.items())
            ),
        )
        index = ArchiveIndex(
            ID,
            tuple(
                ArchiveMember(key, alias, len(sources[path]))
                for key, path, alias in selection
            ),
            state,
        )
        return index, sources, {key: path for key, path, _ in selection}

    def inspect(self, sources, config, *, context):
        return self._open(sources, config, context)[0]

    def read_member(self, sources, index, key, output, config, *, context):
        return self.read_members(
            sources,
            index,
            (key,),
            lambda _: nullcontext(output),
            config,
            context=context,
        )

    def read_members(self, sources, index, member_keys, opened, config, *, context):
        current, originals, selected = self._open(sources, config, context)
        if type(index) is not ArchiveIndex or current != index:
            raise GameAssetError("snapshot", "OneShot desktop resources changed")
        keys = tuple(member_keys)
        if (
            len(keys) > len(selected)
            or len(set(keys)) != len(keys)
            or set(keys) - set(selected)
        ):
            raise GameAssetError(
                "member", "Unknown or duplicated OneShot desktop member"
            )
        for key in keys:
            with opened(key) as output:
                self._write(output, originals[selected[key]])
        if self.inspect(sources, config, context=context) != current:
            raise GameAssetError(
                "source_changed", "OneShot desktop resources changed while reading"
            )

    @staticmethod
    def _write(output, raw):
        try:
            if output.tell() != 0 or output.seek(0, 2) != 0 or output.seek(0) != 0:
                raise ValueError("Expected a blank stream")
            if output.write(raw) != len(raw):
                raise ValueError("Incomplete write")
        except (AttributeError, OSError, TypeError, ValueError) as error:
            raise GameAssetError(
                "stream", "Invalid OneShot desktop output stream"
            ) from error

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        current, originals, selected = self._open(sources, config, context)
        changed = exact_mapping(replacements, len(selected))
        outputs = exact_mapping(outputs, len(originals))
        if (
            type(index) is not ArchiveIndex
            or current != index
            or set(outputs) != set(originals)
            or set(changed) - set(selected)
        ):
            raise GameAssetError(
                "snapshot", "Invalid OneShot desktop rebuild selection"
            )
        distinct((*sources.values(), *changed.values(), *outputs.values()))
        for key, stream in changed.items():
            name = selected[key]
            adapter, fmt = READERS[key]
            raw = read(stream)
            try:
                base = adapter.parse(originals[name], fmt)
                patched = adapter.parse(raw, fmt)
                if [u.key for u in base.units] != [u.key for u in patched.units]:
                    raise GameAssetError(
                        "identity", "OneShot desktop rebuilt member identity changed"
                    )
                edits = {
                    b.key: b.source
                    for a, b in zip(base.units, patched.units, strict=True)
                    if a.source != b.source
                }
                if adapter.render(base, edits, fmt) != raw:
                    raise GameAssetError(
                        "metadata", "OneShot desktop rewrite changed protected bytes"
                    )
            except FormatError as error:
                raise GameAssetError(
                    error.diagnostic.code, "Invalid OneShot desktop member rewrite"
                ) from error
            originals[name] = raw
        if self.inspect(sources, config, context=context) != current:
            raise GameAssetError(
                "source_changed", "OneShot desktop resources changed before export"
            )
        for path, output in outputs.items():
            self._write(output, originals[path])
