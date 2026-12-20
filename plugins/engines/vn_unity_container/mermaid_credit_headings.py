# SPDX-License-Identifier: GPL-3.0-only
"""Optional exact a036 projection for generic credit headings only."""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import re
from struct import pack
import unicodedata

from scriptneko.sdk import ArchiveIndex, ArchiveMember, Document, FormatError, GameAssetError, NativePackageContext, Unit

from .archive import _aliases, _size, _write
from .mermaid_archives import MermaidTextArchive
from .mermaid_compact_en import compress_locale, native, require, same_nodes
from .mermaid_package import LOCALE, MermaidDialoguePackage
from .simple_textasset import decode, encode
from .snapshot import same


FORMAT = 'vn_unity_container:mermaid-credit-group-headings'
PACKAGE = 'vn_unity_container:mermaid-credit-group-headings-package'
VARIANT = 'mermaid-exact-credit-group-headings-v1'
DOCUMENT = 'credit-group-headings'
FORMAT_CONFIG = {'variant': VARIANT}
SOURCE = (2087948, '0053a668c0bd44762a19135ae1b7684683a2facd45d4ee0b90fb8b953d221c06')
MAX_ARCHIVE = 5 * 1024**2
MAX_HEADING = 96
CONFIG = {'variant': MermaidTextArchive.variant, 'offset': 134}
UNITS = tuple(f'staff-heading-{index}' for index in range(1, 6))
SITES = {'en': ('Credit01_EN', (407, 419, 447, 455, 530), 2),
         'ja': ('Credit01_JP', (409, 421, 449, 457, 532), 6)}
INVARIANTS = {'en': '254c47e88ba497cb2922fad4c11679c25712110a8a54bfb0f314e7f434d408bf',
              'ja': 'e959a81e9f7ed7d06a59481054369fc522eeac80134d88aff002fa96a8b8aa6c'}


def plain(text):
    if (type(text) is not str or not text or text != text.strip()
            or any(character in '<>[]' or unicodedata.category(character).startswith(('C', 'Z')) and character != ' '
                   for character in text)):
        raise FormatError('literal', 'A credit heading must be one plain-text line with no control or formatting tokens')
    raw = text.encode('utf-8')
    if len(raw) > MAX_HEADING:
        raise FormatError('limit', 'A credit heading may contain at most 96 UTF-8 bytes')
    return raw


class CreditHeadingsText:
    api_version, version, format_id = 1, '1.0.0', FORMAT

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != FORMAT_CONFIG:
            raise FormatError('config', 'Select the exact credit group headings format')

    def parse(self, raw, config):
        self.validate_config(config)
        if type(raw) is not bytes or not 5 <= len(raw) <= len(UNITS) * (MAX_HEADING + 1):
            raise FormatError('limit', 'The credit heading document exceeds its byte limit')
        try:
            values = raw.decode('utf-8').split('\n')
        except UnicodeDecodeError as error:
            raise FormatError('literal', 'Credit headings require UTF-8') from error
        if len(values) != len(UNITS):
            raise FormatError('metadata', 'Expected exactly five independent credit headings')
        for value in values:
            plain(value)
        return Document(FORMAT, raw, tuple(Unit(key, value) for key, value in zip(UNITS, values, strict=True)), None)

    def render(self, document, replacements, config):
        if type(document) is not Document or document != self.parse(document.raw, config):
            raise FormatError('snapshot', 'The original credit heading selection changed')
        if not isinstance(replacements, Mapping) or set(replacements) - set(UNITS):
            raise FormatError('unknown_key', 'Only the five generic headings may be edited')
        return b'\n'.join(plain(replacements.get(unit.key, unit.source)) for unit in document.units)


def section(native, locale):
    _, rows, spacing = SITES[locale]
    prefix = ('[c0]<space=40px>[N:src=Images/telopbase_l h=60 x=-36 alpha=0.6]<line-height=120px>'
              '<font="TELOPEND" material="TELOPEND_S_Small"><size=120%>'
              f'<cspace=-{spacing}px>[c4]')
    suffix = '[N:src=Images/telopbase_r h=60 x=28 y=-10 alpha=0.6]'
    pattern = re.compile(re.escape(prefix) + r'([^<>\[\]\r\n]+)' + re.escape(suffix) + r'(?:\r?\n|\Z)')
    lines = native.text.splitlines(keepends=True)
    spans = [pattern.fullmatch(lines[index-1]) for index in rows]
    require(all(spans), 'The exact five credit heading records no longer have their expected layout controls')
    return lines, rows, spans


def projection(native, locale):
    _, _, spans = section(native, locale)
    return b'\n'.join(plain(span[1]) for span in spans)


def invariant_digest(records, locale):
    """Bind every TextAsset and all non-heading code units to the exact stock."""
    digest = sha256()
    for name, (key, raw, _) in sorted(records.items()):
        if name == SITES[locale][0]:
            native = decode(raw)
            lines, rows, spans = section(native, locale)
            for i, match in zip(rows, spans, strict=True):
                first, last = match.span(1)
                lines[i-1] = lines[i-1][:first] + '\0' + lines[i-1][last:]
            raw = encode(native, ''.join(lines))
        for value in (key.encode(), name.encode(), raw):
            digest.update(pack('<Q', len(value)))
            digest.update(value)
    return digest.hexdigest()


@dataclass(frozen=True)
class Snapshot:
    source_sha256: str
    archive_key: str
    projected: bytes


class CreditHeadingsPackage:
    api_version, version, can_write, codec_id = 2, '1.0.0', True, PACKAGE

    def __init__(self, cancellation=None):
        self.package = MermaidDialoguePackage(cancellation)
        self.archive = self.package.archive
        self.format = CreditHeadingsText()

    @staticmethod
    def validate_config(config):
        require(isinstance(config, Mapping) and set(config) == {'variant', 'locale'} and config['variant'] == VARIANT
                and config['locale'] in SITES, 'Choose exact English or Japanese credit headings')

    def validate_context(self, config, *, context):
        self.validate_config(config)
        require(type(context) is NativePackageContext and context.source_locale == config['locale'],
                'Credit heading locale differs from the project source locale')

    def snapshot(self, source, locale, *, stock):
        require(_size(source) == SOURCE[0] if stock else 65536 <= _size(source) <= MAX_ARCHIVE,
                'Credit heading carrier exceeds the admitted range')
        index = self.archive.inspect(source, CONFIG)
        if stock:
            require(index.state.digest.hex() == SOURCE[1], 'Only the exact stock a036 may be used')
        records = self.package.objects(source, index, CONFIG)
        if index.state.digest.hex() != SOURCE[1]:
            require(invariant_digest(records, locale) == INVARIANTS[locale],
                    'The credit body, another text member or formatting differs from stock')
        key, raw, _ = records[SITES[locale][0]]
        native = decode(raw)
        return index, native, Snapshot(index.state.digest.hex(), key, projection(native, locale))

    def inspect(self, sources, config, *, context):
        self.validate_context(config, context=context)
        require(isinstance(sources, Mapping) and set(sources) == {LOCALE}, 'Supply only the original a036')
        _, _, state = self.snapshot(sources[LOCALE], config['locale'], stock=False)
        return ArchiveIndex(PACKAGE, (ArchiveMember(DOCUMENT, DOCUMENT + '.txt', len(state.projected)),), state)

    def read_member(self, sources, index, key, output, config, *, context):
        fresh = self.inspect(sources, config, context=context)
        require(type(index) is ArchiveIndex and same(index, fresh) and key == DOCUMENT and not _size(output)
                and not _aliases(output, sources[LOCALE]), 'The credit heading scope or output stream changed')
        _write(output, fresh.state.projected)

    def rebuild_native(self, source, locale, replacement):
        index, native, before = self.snapshot(source, locale, stock=True)
        current = self.format.parse(replacement, FORMAT_CONFIG)
        output = BytesIO()
        changes = {}
        if replacement != before.projected:
            lines, rows, spans = section(native, locale)
            for line, match, unit in zip(rows, spans, current.units, strict=True):
                start, end = match.span(1)
                value = lines[line-1]
                lines[line-1] = value[:start] + unit.source + value[end:]
            changes[before.archive_key] = BytesIO(encode(native, ''.join(lines)))
        self.archive.rebuild(source, index, changes, output, CONFIG)
        return compress_locale(source, output, self.archive, CONFIG) if changes else output.getvalue()

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        fresh = self.inspect(sources, config, context=context)
        require(type(index) is ArchiveIndex and same(index, fresh) and isinstance(replacements, Mapping)
                and not set(replacements) - {DOCUMENT} and isinstance(outputs, Mapping) and set(outputs) == {LOCALE},
                'Only the five generic credit headings may be replaced')
        output, original = outputs[LOCALE], sources[LOCALE]
        require(not _size(output) and not _aliases(output, original), 'The credit heading output must be an empty distinct stream')
        replacement = fresh.state.projected
        if DOCUMENT in replacements:
            value = replacements[DOCUMENT]
            require(not _aliases(value, original) and not _aliases(value, output) and _size(value) <= 485,
                    'The credit heading document requires an independent bounded stream')
            value.seek(0)
            replacement = value.read(486)
        _write(output, self.rebuild_native(original, config['locale'], replacement))


def canonical_stock_copy(original, revised, locale):
    """Prove exact one-member output, then expose only the intact stock block extent."""
    package = CreditHeadingsPackage()
    old_index, _, _ = package.snapshot(original, locale, stock=True)
    new_index, _, state = package.snapshot(revised, locale, stock=False)
    expected = package.rebuild_native(original, locale, state.projected)
    revised.seek(0)
    require(expected == revised.read(MAX_ARCHIVE + 1), 'A credit body, sibling or control changed')
    _, stock_stream, stock = native(original, old_index)
    _, target_stream, changed = native(revised, new_index)
    count = stock.data_end - stock.data_start
    require(len(stock.nodes) == len(changed.nodes) == 1 and same_nodes(stock, changed)
            and changed.nodes[0].offset == stock.expanded and count > 65536,
            'The new credit bundle did not preserve the stock data extent')
    stock_stream.seek(stock.data_start)
    target_stream.seek(changed.data_start)
    require(stock_stream.read(count) == target_stream.read(count), 'The original compressed data blocks changed')
    return [(CONFIG['offset'] + stock.data_start, CONFIG['offset'] + changed.data_start, count)]
