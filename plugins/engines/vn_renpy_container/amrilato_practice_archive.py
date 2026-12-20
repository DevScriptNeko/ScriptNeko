# SPDX-License-Identifier: GPL-3.0-only
"""Private ordinary-editor adapter for archive-local Amrilato practice aliases."""

from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import json
from tempfile import SpooledTemporaryFile

from . import amrilato_english_dictionary_projection as dictionary
from .amrilato_english_dictionary_archive import (
    ARCHIVE_CONFIG, BASE, CARRIER, VIRTUAL_KEY as DICTIONARY_KEY, AmrilatoEnglishDictionaryArchive, stock_member,
)
from .archive import HEADER_SIZE, MAX_ARCHIVE
from .compiled import _controls
from .data_vm import DataVM
from scriptneko.sdk import ArchiveIndex, ArchiveMember, Document, FormatError, GameAssetError, Unit
from . import amrilato_practice_data as proof, amrilato_practice_matching as practice_alias_filter

from .amrilato_practice_carrier import DEFINE_PIN, MAX_BYTES as ALIAS_CARRIER_LIMIT, TARGET, build, read_with_authored

CODEC = "vn_renpy_container:amrilato-en-practice-display-rpa"
FORMAT = "vn_renpy_container:amrilato-en-practice-display-aliases"
MEMBER = "amrilato-practice-display"
VIRTUAL = "scriptneko-amrilato-en-practice-display.json"
LIMIT = 512 * 1024


def encode(names, targets):
    return dictionary.stable_json([[identity, original, targets.get(identity, original)]
                                   for identity, original in sorted(names.items())])


def parse(raw):
    if type(raw) is not bytes or not 0 < len(raw) <= LIMIT:
        raise FormatError("alias_scope", "Unexpected practice alias projection size")
    try:
        rows = json.loads(raw)
        if not isinstance(rows, list) or len(rows) != 36:
            raise ValueError
        names, edits = {}, {}
        for identity, original, target in rows:
            if (type(identity) is not str or type(original) is not str or type(target) is not str
                    or identity in names or sha256(original.encode()).hexdigest() != identity
                    or not original.strip() or not target.strip() or len(target.encode()) > 4096
                    or "\r" in target or "\n" in target or _controls(original) is None
                    or _controls(target) != _controls(original)):
                raise ValueError
            names[identity] = original
            if target != original:
                edits[identity] = target
        if raw != encode(names, edits):
            raise ValueError
        return names, edits
    except (TypeError, RecursionError, UnicodeError, ValueError) as error:
        raise FormatError("alias_scope", "The practice display aliases changed a source key or formatting control") from error


class PracticeDisplayFormat:
    api_version = 1
    version = "1.0.0"
    format_id = FORMAT

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != {"variant": "amrilato-en-practice-display-v1"}:
            raise FormatError("config", "Select the exact English practice display route")

    def parse(self, raw, config):
        self.validate_config(config)
        names, targets = parse(raw)
        return Document(FORMAT, raw, tuple(Unit(key, targets.get(key, source), order=index)
                        for index, (key, source) in enumerate(names.items())), None)

    def render(self, document, replacements, config):
        if type(document) is not Document or self.parse(document.raw, config) != document:
            raise FormatError("alias_scope", "Expected the original practice display snapshot")
        names, existing = parse(document.raw)
        if not isinstance(replacements, Mapping) or replacements.keys() - names.keys():
            raise FormatError("alias_scope", "An edit targets an unknown practice display key")
        after = encode(names, existing | dict(replacements))
        self.parse(after, config)
        return after


@dataclass(frozen=True, slots=True)
class Snapshot:
    ordinary: ArchiveIndex
    document: bytes
    define: bytes
    native_dictionary: bytes


def exact_names(native_dictionary):
    return {sha256(name.encode()).hexdigest(): name for name, _ in proof.name_rows(native_dictionary)}


def payload(define, native_dictionary, dictionary_text, pin, edits):
    if not edits:
        return None
    names = exact_names(native_dictionary)
    if edits.keys() - names.keys() or sha256(define).hexdigest() != DEFINE_PIN:
        raise ValueError("Unknown stock practice name or definition")
    source, targets = dictionary.parse_table(dictionary_text, pin)
    ruby = {source[key][0]: value for key, value in targets.items() if source[key][1] == "ruby"}
    formats, transliteration = proof.routes(define)
    fragments = proof.render(formats, transliteration, proof.name_rows(native_dictionary),
                             {names[key]: choice for key, choice in edits.items()}, ruby)
    rows = practice_alias_filter.records(fragments)
    return build(rows, len(define), authored=tuple(sorted(edits.items())))


class PracticeDisplayArchive:
    api_version = 1
    version = "1.0.0"
    can_write = True
    codec_id = CODEC
    validate_config = staticmethod(AmrilatoEnglishDictionaryArchive.validate_config)

    def __init__(self, cancellation=None):
        self.parent = AmrilatoEnglishDictionaryArchive(cancellation)
        self.cancellation = self.parent.cancellation
        self.native = self.parent.native

    def inspect(self, source, config):
        self.validate_config(config)
        # Reject malformed member budgets before the inherited decoder allocates
        # buffers or the practice reader attempts to decode the fixed sidecar.
        raw_index = self.native.inspect(source, ARCHIVE_CONFIG)
        sizes = {member.name: member.size for member in raw_index.members}
        if (sizes.get(BASE) != 60718 or sizes.get("01define.rpyc") != 122574
                or sizes.get(TARGET, 0) > ALIAS_CARRIER_LIMIT or sizes.get(CARRIER, 0) > 32 * 1024**2):
            raise GameAssetError("source_fingerprint", "The English practice archive member sizes differ")
        parent = self.parent.inspect(source, config)
        native = parent.state.index
        physical = {member.name: member for member in native.members}
        define = stock_member(self.native, source, native, physical["01define.rpyc"])
        stock = stock_member(self.native, source, native, physical[BASE])
        if sha256(define).hexdigest() != DEFINE_PIN or VIRTUAL in physical:
            raise GameAssetError("source_fingerprint", "The English practice display definition differs")
        names = exact_names(stock)
        authored = {}
        try:
            if TARGET in physical:
                existing = stock_member(self.native, source, native, physical[TARGET])
                _, items = read_with_authored(existing, len(define))
                authored = dict(items)
                if existing != payload(define, stock, parent.state.projected, parent.state.pin, authored):
                    raise ValueError("Unexpected native practice display sidecar")
            document = encode(names, authored)
            parse(document)
        except (FormatError, AssertionError, SyntaxError, RecursionError, ValueError) as error:
            raise GameAssetError("source_fingerprint", "The installed practice alias table differs") from error
        members = tuple(member for member in parent.members if member.name != TARGET)
        return ArchiveIndex(CODEC, members + (ArchiveMember(MEMBER, VIRTUAL, len(document)),),
                            Snapshot(parent, document, define, stock))

    def checked_alias(self, source, index, config):
        if type(index) is not ArchiveIndex or index.codec_id != CODEC or type(index.state) is not Snapshot:
            raise GameAssetError("index", "Expected the English Amrilato practice archive snapshot")
        fresh = self.inspect(source, config)
        if fresh != index or fresh.state != index.state:
            raise GameAssetError("source_changed", "The practice alias archive snapshot changed")
        return fresh.state

    def read_member(self, source, index, member_key, output, config):
        self.validate_config(config)
        if type(index) is not ArchiveIndex or index.codec_id != CODEC or type(index.state) is not Snapshot:
            raise GameAssetError("index", "Expected the English Amrilato practice archive snapshot")
        if member_key == MEMBER:
            snap = self.checked_alias(source, index, config)
            self.native.output(source, output)
            self.native.write(output, snap.document)
        else:
            index.member(member_key)
            self.parent.read_member(source, index.state.ordinary, member_key, output, config)

    def append_generated_alias(self, source, output, raw):
        index = self.native.inspect(source, ARCHIVE_CONFIG)
        state = index.state
        entries = [(row.name, row.state.offset, row.size) for row in index.members]
        if any(name == TARGET for name, _, _ in entries):
            raise GameAssetError("source_fingerprint", "A practice alias already exists in the original")
        entries.append((TARGET, state.size, len(raw)))
        encoded = self.native.encode_native_index(entries, state.public_key)
        DataVM(encoded, self.cancellation, sparse_py2_memo=self.native.sparse_py2_memo).run()
        index_bytes = self.native.compress_index(encoded)
        offset = state.size + len(raw)
        if offset + len(index_bytes) > MAX_ARCHIVE:
            raise GameAssetError("limit", "The Amrilato archive exceeds the supported size")
        self.native.output(source, output)
        self.native.write(output, f"RPA-3.0 {offset:016x} {state.public_key:08x}\n".encode("ascii"))
        self.native.copy(source, HEADER_SIZE, state.size - HEADER_SIZE, output)
        self.native.write(output, raw)
        self.native.write(output, index_bytes)

    def rebuild(self, source, index, replacements, output, config):
        snapshot = self.checked_alias(source, index, config)
        self.native.output(source, output)
        if not isinstance(replacements, Mapping) or set(replacements) - {row.key for row in index.members}:
            raise GameAssetError("contract", "Expected known and bounded practice archive replacements")
        other = dict(replacements)
        practice = other.pop(MEMBER, None)
        authored = None
        if practice is not None:
            try:
                if practice is source or practice is output:
                    raise ValueError("An input or output cannot also be an alias replacement")
                practice.seek(0)
                names, choices = parse(practice.read(LIMIT + 1))
                if names != exact_names(snapshot.native_dictionary):
                    raise ValueError("The practice identities changed")
                text = snapshot.ordinary.state.projected
                if DICTIONARY_KEY in other:
                    stream = other[DICTIONARY_KEY]
                    if stream is source or stream is output:
                        raise ValueError("An input or output cannot also be a dictionary replacement")
                    stream.seek(0)
                    text = stream.read(dictionary.DOCUMENT_LIMIT + 1)
                    stream.seek(0)
                authored = payload(snapshot.define, snapshot.native_dictionary, text, snapshot.ordinary.state.pin, choices)
            except (FormatError, AssertionError, SyntaxError, ValueError) as error:
                raise GameAssetError("native_replacement", "The practice alias cannot preserve the original display structure") from error
        if authored is None:
            self.parent.rebuild(source, snapshot.ordinary, other, output, config)
            return
        with SpooledTemporaryFile(max_size=24 * 1024**2) as rebuilt:
            self.parent.rebuild(source, snapshot.ordinary, other, rebuilt, config)
            self.append_generated_alias(rebuilt, output, authored)
        self.cancellation.check()
